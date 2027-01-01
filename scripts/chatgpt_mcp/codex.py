"""Talks to the user's own Codex client through ``codex app-server``.

The sign-in of this way stays where OpenAI's client keeps it: this file never reads, holds or sends
a credential. It starts the installed ``codex`` command and exchanges JSON lines with it, the
interface OpenAI documents at https://learn.chatgpt.com/docs/app-server.
"""

from __future__ import annotations

import itertools
import json
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Mapping
from typing import Any, Callable, Optional

from . import __version__
from .mcp_stdio import ToolError
from .quota import compare

INSTALL = "https://learn.chatgpt.com/docs/codex/cli"
# A gateway set as Codex's default provider would bill somebody else, so it is never used.
PROVIDER = "openai"
_SURE_FOR_S = 300.0
_LIMITS_FOR_S = 60.0

# Everything else stays out of the client's environment. OPENAI_API_KEY above all: Codex can
# fall back to it, and then a call is billed per token.
_KEPT_ENV = frozenset({
    "ALL_PROXY", "APPDATA", "CODEX_HOME", "COMSPEC", "DBUS_SESSION_BUS_ADDRESS", "HOME",
    "HOMEDRIVE", "HOMEPATH", "HTTPS_PROXY", "HTTP_PROXY", "LANG", "LC_ALL", "LC_CTYPE",
    "LOCALAPPDATA", "LOGNAME", "NO_PROXY", "PATH", "PATHEXT", "PROGRAMDATA", "PROGRAMFILES",
    "SHELL", "SSL_CERT_DIR", "SSL_CERT_FILE", "SYSTEMDRIVE", "SYSTEMROOT", "TEMP", "TMP",
    "TMPDIR", "USER", "USERDOMAIN", "USERNAME", "USERPROFILE", "WINDIR", "XDG_CONFIG_HOME",
    "XDG_DATA_HOME", "XDG_RUNTIME_DIR", "__CF_USER_TEXT_ENCODING",
})  # fmt: skip
_QUIET = [
    "item/agentMessage/delta",
    "item/reasoning/summaryPartAdded",
    "item/reasoning/summaryTextDelta",
    "item/reasoning/textDelta",
    "item/commandExecution/outputDelta",
    "thread/realtime/outputAudio/delta",
]
# Nobody sits in front of this server, so whatever Codex would ask a person is declined.
_DECLINED: dict[str, Any] = {
    "item/commandExecution/requestApproval": {"decision": "decline"},
    "item/fileChange/requestApproval": {"decision": "decline"},
    "item/permissions/requestApproval": {"permissions": {}},
    "mcpServer/elicitation/request": {"action": "decline", "content": None},
    "item/tool/requestUserInput": {"answers": {}},
}

Watcher = Callable[[str, dict[str, Any]], None]


class RpcFailed(Exception):
    """Codex answered a request with an error."""


class NoCodex(ToolError):
    """The Codex CLI is not installed."""


class NotSignedIn(ToolError):
    """Codex is there, but without a sign-in."""


class PlanExhausted(ToolError):
    """Confirmed included-quota exhaustion, before any work was submitted."""


class Settings:
    def __init__(self, env: Mapping[str, str]):
        def read(name: str) -> str:
            value = (env.get(name) or "").strip()
            return "" if value.startswith("${") else value

        home = os.path.expanduser("~")
        self.data_dir = read("PLUGIN_DATA") or os.path.join(home, ".chatgpt-mcp")
        output = read("CHATGPT_MCP_OUTPUT_DIR") or os.path.join(self.data_dir, "outputs")
        self.output_dir = os.path.abspath(os.path.expanduser(output))
        # Not in the plugin's own data folder: a reinstalled plugin must not lose sign-ins.
        accounts = read("CHATGPT_MCP_ACCOUNTS_DIR") or os.path.join(
            home, ".chatgpt-mcp", "accounts"
        )
        self.accounts_dir = os.path.abspath(os.path.expanduser(accounts))
        self.codex_home = read("CODEX_HOME") or os.path.join(home, ".codex")
        self.binary = read("CHATGPT_MCP_CODEX")
        order = read("CHATGPT_MCP_ACCOUNT_ORDER")
        self.account_order = order.split(",") if order else []
        self.allow_credits = read("CHATGPT_MCP_ALLOW_CREDITS").lower() in ("on", "1", "true", "yes")

    @property
    def private_dirs(self) -> tuple[str, ...]:
        """Where sign-ins are kept, so nothing is ever read from or written to there."""
        return self.accounts_dir, os.path.abspath(os.path.expanduser(self.codex_home))

    @property
    def empty_dir(self) -> str:
        """A folder with nothing in it, for everything that is not about the user's code."""
        path = os.path.join(os.path.realpath(self.data_dir), "empty")
        os.makedirs(path, exist_ok=True)
        return path


def _extra_path() -> list[str]:
    home = os.path.expanduser("~")
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA", "")
        return [os.path.join(local, "Programs", "OpenAI", "Codex", "bin")] if local else []
    return [os.path.join(home, ".local", "bin"), "/opt/homebrew/bin", "/usr/local/bin"]


def find_codex(settings: Settings) -> str:
    """The client's full path. Apps started from a dock have a short PATH, so look around."""
    if settings.binary:
        chosen = os.path.expanduser(settings.binary)
        if not os.path.isfile(chosen):
            raise ToolError(f"CHATGPT_MCP_CODEX points to {chosen}, which does not exist.")
        return chosen
    name = "codex.exe" if os.name == "nt" else "codex"
    for folder in _extra_path():
        place = os.path.join(folder, name)
        if os.path.isfile(place) and os.access(place, os.X_OK):
            return place
    found = shutil.which("codex")
    if found:
        return found
    raise NoCodex(
        "The Codex CLI is not installed on this computer. Everything but code work goes without "
        "it: chatgpt_add_account opens OpenAI's sign-in page. Code reviews and code tasks need "
        f"Codex, which the user can install from {INSTALL} and sign in to with `codex login`, "
        "choosing ChatGPT."
    )


def has_codex(settings: Settings) -> bool:
    try:
        return bool(find_codex(settings))
    except NoCodex:
        return False
    except ToolError:
        return True  # A wrong CHATGPT_MCP_CODEX is a mistake to hear about, not a missing Codex.


def environment(home: str = "") -> dict[str, str]:
    """What Codex gets to see. ``home`` is the folder of an account other than the user's own."""
    env = {k: v for k, v in os.environ.items() if k.upper() in _KEPT_ENV}
    if home:
        env["CODEX_HOME"] = home
    folders = [f for f in env.get("PATH", "").split(os.pathsep) if f]
    env["PATH"] = os.pathsep.join(folders + [f for f in _extra_path() if f not in folders])
    return env


class Connection:
    """One running ``codex app-server`` and everything that waits for its messages."""

    steers = True

    def __init__(self, command: list[str], cwd: str, on_account: Watcher, home: str = ""):
        self._on_account = on_account
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._pending: dict[int, dict[str, Any]] = {}
        self._watchers: dict[str, Watcher] = {}
        self._errors: list[str] = []
        self.closed = threading.Event()
        try:
            self._process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=cwd,
                env=environment(home),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as exc:
            raise ToolError(f"Codex could not be started: {exc.strerror}.") from None
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._drain_errors, daemon=True).start()

    # -- wire --

    def _send(self, message: dict[str, Any]) -> None:
        raw = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8", "replace"
        )
        with self._write_lock:
            try:
                assert self._process.stdin is not None
                self._process.stdin.write(raw + b"\n")
                self._process.stdin.flush()
            except (OSError, ValueError):
                self._end()

    def request(self, method: str, params: Any = None, timeout: float = 60.0) -> dict[str, Any]:
        number = next(self._ids)
        slot: dict[str, Any] = {"done": threading.Event()}
        with self._lock:
            self._pending[number] = slot
        message: dict[str, Any] = {"id": number, "method": method}
        if params is not None:
            message["params"] = params
        if not self.closed.is_set():
            self._send(message)
        else:
            slot["done"].set()
        answered = slot["done"].wait(timeout)
        with self._lock:
            self._pending.pop(number, None)
        answer = slot.get("answer")
        if answer is None:
            if answered:
                raise ToolError(f"Codex stopped unexpectedly. {self.last_words()}".strip())
            raise ToolError(f"Codex did not answer {method} in {timeout:.0f} seconds.")
        if "error" in answer:
            error = answer["error"]
            said = error.get("message") if isinstance(error, dict) else error
            raise RpcFailed(str(said or "unknown error")[:600])
        result = answer.get("result")
        return result if isinstance(result, dict) else {}

    def notify(self, method: str) -> None:
        self._send({"method": method})

    def watch(self, thread_id: str, watcher: Optional[Watcher]) -> None:
        """Send this thread's events to ``watcher``; None ends that."""
        with self._lock:
            if watcher is None:
                self._watchers.pop(thread_id, None)
            else:
                self._watchers[thread_id] = watcher

    def _read(self) -> None:
        assert self._process.stdout is not None
        for line in self._process.stdout:
            try:
                message = json.loads(line.decode("utf-8", "replace"))
            except ValueError:
                continue
            if isinstance(message, dict):
                self._receive(message)
        self._end()

    def _receive(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        if not isinstance(method, str):
            with self._lock:
                slot = self._pending.get(message.get("id"))  # type: ignore[arg-type]
            if slot:
                slot["answer"] = message
                slot["done"].set()
            return
        if "id" in message:
            reply: dict[str, Any] = {"id": message["id"]}
            if method in _DECLINED:
                reply["result"] = _DECLINED[method]
            else:
                reply["error"] = {"code": -32601, "message": "Not supported by this client"}
            self._send(reply)
            return
        params = message.get("params")
        params = params if isinstance(params, dict) else {}
        if method.startswith("account/"):
            self._on_account(method, params)
            return
        with self._lock:
            watcher = self._watchers.get(str(params.get("threadId")))
        if watcher:
            watcher(method, params)

    def _drain_errors(self) -> None:
        assert self._process.stderr is not None
        for line in self._process.stderr:
            self._errors.append(line.decode("utf-8", "replace").strip())
            del self._errors[:-20]

    def last_words(self) -> str:
        said = re.sub(r"\x1b\[[0-9;]*m", "", " ".join(self._errors[-3:]))
        return re.sub(r"(?i)(bearer\s+|\bsk-|\beyJ)\S+", r"\1[hidden]", said)[-400:]

    def _end(self) -> None:
        with self._lock:
            if self.closed.is_set():
                return
            self.closed.set()
            waiting = list(self._pending.values())
            watchers = list(self._watchers.values())
        for slot in waiting:
            slot["done"].set()
        for watcher in watchers:
            watcher("closed", {})

    def close(self) -> None:
        """Codex shuts down by itself when its input ends."""
        try:
            if self._process.stdin:
                self._process.stdin.close()
            self._process.wait(5)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            self._process.kill()
            try:
                self._process.wait(2)
            except (OSError, subprocess.TimeoutExpired):
                pass


class Measurement:
    """A pair of reads on the same Codex connection, shared by jobs and live voice."""

    def __init__(self, codex: Codex, included_only: bool = False):
        self.codex = codex
        with codex.measure_lock:
            self.before = codex.require_plan(included_only)
            self.overlap = bool(codex.measuring)
            for other in codex.measuring:
                other.overlap = True
            codex.measuring.add(self)

    def cancel(self) -> None:
        with self.codex.measure_lock:
            self.codex.measuring.discard(self)

    def finish(self, connection: Connection) -> dict[str, Any]:
        try:
            after = connection.request("account/rateLimits/read", timeout=5)
        except (RpcFailed, ToolError):
            after = {}
        finally:
            self.cancel()
        before, self.before = self.before, {}
        return compare(before, after, self.overlap)


class Codex:
    """One account's Codex client: started when first needed, started again if it stops."""

    def __init__(self, settings: Settings, name: str = "default", home: str = ""):
        self.settings, self.name, self.home = settings, name, home
        self.sign_ins: dict[str, dict[str, Any]] = {}  # How each sign-in ended, by its ID.
        self.version = ""
        self._connection: Optional[Connection] = None
        self._lock = threading.RLock()
        self._account: tuple[float, dict[str, Any]] = (0.0, {})
        self._limits: tuple[float, dict[str, Any]] = (0.0, {})
        self._servers: list[str] = []
        self.measure_lock = threading.Lock()
        self.measuring: set[Measurement] = set()

    # -- connection --

    def connect(self) -> Connection:
        with self._lock:
            if self._connection and not self._connection.closed.is_set():
                return self._connection
            command = [find_codex(self.settings), "app-server"]
            connection = Connection(
                command, self.settings.empty_dir, self._account_event, self.home
            )
            info = {"name": "is_chatgpt_mcp", "title": "is-chatgpt-mcp", "version": __version__}
            wants = {"experimentalApi": True, "optOutNotificationMethods": _QUIET}
            try:
                hello = connection.request(
                    "initialize", {"clientInfo": info, "capabilities": wants}, 30
                )
            except (RpcFailed, ToolError) as exc:
                connection.close()
                raise ToolError(
                    f"Codex did not start its app server: {exc} An old version can be the reason; "
                    "`codex update` brings the newest."
                ) from None
            connection.notify("initialized")
            found = re.search(r"/(\d+\.\d+\.\d+\S*)", str(hello.get("userAgent") or ""))
            self.version = found.group(1) if found else ""
            self._account = self._limits = (0.0, {})
            self._servers = self._configured_servers(connection)
            self._connection = connection
            return connection

    @staticmethod
    def _configured_servers(connection: Connection, cwd: Optional[str] = None) -> list[str]:
        """Names of the MCP servers in the user's Codex settings, so that they can stay off."""
        params: dict[str, Any] = {"includeLayers": False}
        if cwd:
            params["cwd"] = cwd  # A trusted project can bring servers of its own.
        try:
            config = connection.request("config/read", params).get("config")
        except RpcFailed:
            return []
        servers = config.get("mcp_servers") if isinstance(config, dict) else None
        return [str(name) for name in servers] if isinstance(servers, dict) else []

    def ask(self, method: str, params: Any = None, timeout: float = 60.0) -> dict[str, Any]:
        """A request that starts no model turn."""
        try:
            return self.connect().request(method, params, timeout)
        except RpcFailed as exc:
            raise ToolError(f"Codex refused {method}: {exc}") from None

    def close(self) -> None:
        with self._lock:
            if self._connection:
                self._connection.close()

    # -- account --

    def _account_event(self, method: str, params: dict[str, Any]) -> None:
        if method == "account/login/completed":
            self.sign_ins[str(params.get("loginId"))] = params
        # The others hold only a part of the picture, so the next look reads it again.
        if method == "account/updated":
            self._account = (0.0, {})
        self._limits = (0.0, {})

    def forget_account(self) -> None:
        self._account = self._limits = (0.0, {})

    def account(self) -> dict[str, Any]:
        """The signed-in ChatGPT account. Anything billed per token is refused."""
        read_at, account = self._account
        if account and time.monotonic() - read_at < _SURE_FOR_S:
            return account
        found = self.ask("account/read", {"refreshToken": False}).get("account")
        if not isinstance(found, dict) and self.home:
            raise NotSignedIn(
                f"The account {self.name} is not signed in any more. chatgpt_add_account with the "
                "same name opens OpenAI's sign-in page again."
            )
        if not isinstance(found, dict):
            raise NotSignedIn(
                "Codex is not signed in. The user can run `codex login` in a terminal and choose "
                "ChatGPT. For everything but code work, chatgpt_add_account with "
                "without_codex=true signs in through the browser instead."
            )
        if found.get("type") != "chatgpt" and self.home:
            raise ToolError(
                f"The account {self.name} is signed in with an API key, which is billed per use, "
                "so nothing was started. Remove it and add it again with ChatGPT."
            )
        if found.get("type") != "chatgpt":
            raise ToolError(
                "Codex is signed in with an API key or another provider, which is billed per use "
                "instead of using the ChatGPT plan, so nothing was started. The user can switch "
                "with `codex logout` and then `codex login`, choosing ChatGPT."
            )
        self._account = (time.monotonic(), found)
        return found

    def limits(self, fresh: bool = False) -> dict[str, Any]:
        """The plan's limits as Codex reports them. Uses no model turn."""
        self.account()
        read_at, limits = self._limits
        if fresh or not limits or time.monotonic() - read_at > _LIMITS_FOR_S:
            limits = self.ask("account/rateLimits/read")
            self._limits = (time.monotonic(), limits)
        return limits

    def require_plan(self, included_only: bool = False) -> dict[str, Any]:
        """Refuse to start a turn that would be paid with money or credits."""
        try:
            self.account()
            limits = self.limits(fresh=True)
        except ToolError as exc:
            raise ToolError(f"Nothing was started. {exc}") from None
        whose = f"the limit of the account {self.name}" if self.home else "the ChatGPT plan's limit"
        return check_plan(limits, whose, self.settings.allow_credits, included_only)

    # -- threads --

    def locked(self, cwd: Optional[str] = None, **features: bool) -> dict[str, Any]:
        """Settings for one thread that keep the user's tools, servers and hooks out of it."""
        servers = self._configured_servers(self.connect(), cwd) if cwd else self._servers
        off = (
            "apps", "browser_use", "computer_use", "goals", "hooks",
            "image_generation", "memories", "multi_agent", "multi_agent_v2", "plugins",
            "shell_tool", "view_image",
        )  # fmt: skip
        return {
            "features": {**dict.fromkeys(off, False), **features},
            "mcp_servers": {name: {"enabled": False} for name in servers},
            "agents": {"enabled": False},
            "skills": {"include_instructions": False, "bundled": {"enabled": False}},
            "web_search": "disabled",
        }

    def start_thread(self, connection: Connection, **options: Any) -> dict[str, Any]:
        params = {
            "ephemeral": True,
            "approvalPolicy": "never",
            "modelProvider": PROVIDER,
            **options,
        }
        try:
            started = connection.request("thread/start", params, 90)
        except RpcFailed as exc:
            raise ToolError(f"Codex could not start: {exc}") from None
        if not isinstance(started.get("thread"), dict):
            raise ToolError("Codex started no conversation.")
        return started

    def models(self) -> list[dict[str, Any]]:
        found = self.ask("model/list", {"limit": 100}).get("data")
        return [m for m in found or [] if isinstance(m, dict) and m.get("model")]


def check_plan(
    limits: dict[str, Any], whose: str, allow_credits: bool, included_only: bool = False
) -> dict[str, Any]:
    """Hand ``limits`` back if the plan pays for the next job, and refuse it otherwise."""
    bucket = limits.get("rateLimits")
    bucket = bucket if isinstance(bucket, dict) else {}
    state = plan_state(limits)
    if state == "available":
        return limits
    if state != "exhausted":
        raise ToolError("Nothing was started: cannot confirm ordinary plan access.")
    if not included_only and allow_credits and credits_left(bucket):
        return limits
    full = [w for w in windows(bucket) if w["used_percent"] >= 100]
    resets = [w["resets"] for w in full if w.get("resets")]
    when = f" It resets at {max(resets)}." if resets else ""
    spare = ""
    if not included_only and credits_left(bucket):
        spare = (
            " The account has extra credits, which cost money, so they are not used unless "
            "the user sets CHATGPT_MCP_ALLOW_CREDITS=on."
        )
    raise PlanExhausted(f"Nothing was started: {whose} is used up.{when}{spare}")


def plan_state(limits: dict[str, Any]) -> str:
    """Only an exhausted ordinary quota makes the next account eligible."""
    bucket = limits.get("rateLimits")
    if not isinstance(bucket, dict):
        return "unknown"
    reached = bucket.get("rateLimitReachedType")
    if reached not in (None, "rate_limit_reached") or bucket.get("spendControlReached"):
        return "blocked"
    values = []
    for name in ("primary", "secondary"):
        window = bucket.get(name)
        if window is None:
            continue
        used = window.get("usedPercent") if isinstance(window, dict) else None
        if type(used) not in (int, float) or not 0 <= used <= 100:
            return "unknown"
        values.append(used)
    if reached or 100 in values:
        return "exhausted"
    if limits.get("ordinaryUsageAllowed") is False or not values:
        return "unknown"
    return "available"


def _span(seconds: float) -> str:
    minutes = max(1, int(round(seconds / 60)))
    days, rem = divmod(minutes, 1440)
    hours, mins = divmod(rem, 60)
    if days:
        return f"{days}d {hours}h" if hours else f"{days}d"
    if hours:
        return f"{hours}h {mins}m" if mins else f"{hours}h"
    return f"{mins}m"


def windows(bucket: dict[str, Any]) -> list[dict[str, Any]]:
    """The limit's windows in plain numbers, with reset countdown and burn-rate pace."""
    found = []
    now = time.time()
    for name in ("primary", "secondary"):
        raw = bucket.get(name)
        if not isinstance(raw, dict) or not isinstance(raw.get("usedPercent"), (int, float)):
            continue
        used = float(raw["usedPercent"])
        window: dict[str, Any] = {
            "window": name,
            "used_percent": round(used, 1),
            "left_percent": round(max(0.0, 100.0 - used), 1),
        }
        minutes = raw.get("windowDurationMins")
        if isinstance(minutes, (int, float)) and minutes > 0:
            hours = minutes / 60
            window["window"] = f"{hours:g} hours" if hours < 24 else f"{hours / 24:g} days"
        resets = raw.get("resetsAt")
        if isinstance(resets, (int, float)) and resets > 0:
            window["resets"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(resets))
            remaining = resets - now
            if remaining > 0:
                window["resets_in"] = _span(remaining)
                if isinstance(minutes, (int, float)) and minutes > 0 and 0 < used < 100:
                    duration = minutes * 60.0
                    elapsed = max(0.0, min(duration, duration - remaining))
                    expected = (elapsed / duration) * 100.0
                    if expected >= 3.0 and elapsed > 0:
                        delta = used - expected
                        eta = (100.0 - used) / (used / elapsed)
                        if eta < remaining:
                            window["runs_out_in"] = _span(eta)
                            window["pace"] = (
                                "high_risk" if (delta >= 25 or eta < remaining * 0.5) else "fast"
                            )
                        else:
                            window["pace"] = "on_track"
        found.append(window)
    return found


def spend_limit(bucket: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Codex 0.180.0 enterprise/team spend-control limit, when present."""
    raw = bucket.get("individualLimit")
    if not isinstance(raw, dict):
        return None
    limit = raw.get("limit")
    info: dict[str, Any] = {
        "used": str(raw.get("used") or "0"),
        "limit": str(limit) if limit is not None else "",
        "unit": str(raw.get("unit") or "credit"),
    }
    if limit != "unlimited" and isinstance(raw.get("remainingPercent"), (int, float)):
        info["left_percent"] = round(float(raw["remainingPercent"]), 1)
    resets = raw.get("resetsAt")
    if isinstance(resets, (int, float)) and resets > 0:
        info["resets"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(resets))
        if resets > time.time():
            info["resets_in"] = _span(resets - time.time())
    return info


def credits_left(bucket: dict[str, Any]) -> bool:
    raw = bucket.get("credits")
    return isinstance(raw, dict) and bool(raw.get("hasCredits") or raw.get("unlimited"))
