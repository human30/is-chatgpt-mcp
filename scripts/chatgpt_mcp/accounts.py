"""Several ChatGPT accounts side by side, each with a Codex folder and a Codex client of its own.

Codex keeps one sign-in per ``CODEX_HOME`` folder. The account called ``default`` is the one the
user already has in Codex, and nothing about it changes. Every other account gets a folder here,
and the user signs in to it on OpenAI's own page: this file never sees a password or a token.
The caller can pin an account or authorize an order for new jobs. Started jobs never move.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import threading
import time
import unicodedata
from typing import Any, Callable, Optional

from .statusline import save_limits
from .codex import Codex, RpcFailed, Settings
from .mcp_stdio import Call, ToolError
from .runs import Runs

DEFAULT = "default"
_MARK = "registered"  # Written once a sign-in worked, because a keychain leaves no file.
_MODELS_FOR_S = 300.0


class Account:
    """One account and everything that belongs to it: client, limits, jobs and conversations."""

    def __init__(self, name: str, codex: Codex):
        self.name, self.codex = name, codex
        self.runs = Runs(codex)
        self._models: tuple[float, list[dict[str, Any]]] = (0.0, [])

    def models(self, fresh: bool = False) -> list[dict[str, Any]]:
        read_at, models = self._models
        if fresh or not models or time.monotonic() - read_at > _MODELS_FOR_S:
            self.codex.account()
            models = self.codex.models()
            self._models = (time.monotonic(), models)
        return models


class _SignIn:
    """A sign-in page that the user has not finished yet."""

    def __init__(self, name: str, codex: Codex, new: bool):
        self.name, self.codex, self.new = name, codex, new
        self.connection: Any = None
        self.login_id = self.page = ""


def first_settings(home: str) -> str:
    """The settings a new account starts with.

    Sign-ins are kept where the user lets Codex keep them. Codex's plugin catalogue stays off,
    because it is never used here and would be downloaded once more for every account.
    """
    settings = "[features]\nplugins = false\n"
    try:
        with open(os.path.join(home, "config.toml"), encoding="utf-8") as handle:
            top = re.split(r"(?m)^\s*\[", handle.read(), maxsplit=1)[0]
    except (OSError, UnicodeDecodeError):
        return settings
    found = re.search(r"(?m)^\s*cli_auth_credentials_store\s*=\s*[\"'](\w+)[\"']", top)
    return (f'cli_auth_credentials_store = "{found.group(1)}"\n' if found else "") + settings


class Accounts:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._open: dict[str, Account] = {}
        self._signing: Optional[_SignIn] = None
        self._lock = threading.RLock()

    # -- looking up --

    def names(self) -> list[str]:
        """All accounts, the user's own Codex sign-in first."""
        try:
            found = sorted(os.listdir(self.settings.accounts_dir))
        except OSError:
            found = []
        marks = (_MARK, "auth.json")  # The second one after `codex login` in a terminal.
        return [DEFAULT] + [
            name
            for name in (unicodedata.normalize("NFC", entry) for entry in found)
            if name != DEFAULT
            and any(os.path.isfile(os.path.join(self._folder(name), mark)) for mark in marks)
        ]

    def several(self) -> bool:
        return len(self.names()) > 1

    def get(self, name: Optional[str] = None) -> Account:
        asked = _plain(name) if name and name.strip() else DEFAULT
        wanted = self._registered(asked)
        if wanted is None:
            raise ToolError(
                f"No account is called {asked!r}. Registered: {', '.join(self.names())}. "
                "chatgpt_add_account registers another one when the user asks for it."
            )
        with self._lock:
            account = self._open.get(wanted)
            if account is None:
                account = self._open[wanted] = Account(wanted, self._codex(wanted))
            return account

    def pool(self, order: list[str]) -> list[Account]:
        """Resolve the entire explicit list before routing anything. Never discover alternates."""
        accounts = [self.get(_plain(name)) for name in order]
        if len(set(accounts)) != len(accounts):
            raise ToolError("Each account in the account order must be different.")
        return accounts

    def _registered(self, plain: str) -> Optional[str]:
        """The name as its folder spells it: one made in a terminal can have capitals."""
        return next((name for name in self.names() if name.lower() == plain), None)

    def opened(self) -> list[Account]:
        with self._lock:
            return list(self._open.values())

    def _folder(self, name: str) -> str:
        return os.path.join(self.settings.accounts_dir, name)

    def _codex(self, name: str) -> Codex:
        return Codex(self.settings, name, "" if name == DEFAULT else self._folder(name))

    # -- signing in --

    def add(self, name: str, show: Callable[[str], bool], seconds: float, call: Call) -> Any:
        """Open OpenAI's sign-in page for ``name`` and wait until the user is through."""
        name = _plain(name)
        if name == DEFAULT:
            raise ToolError(
                "default is the sign-in that Codex already has; `codex login` in a terminal "
                "changes it. Pick another name for a further account."
            )
        name = self._registered(name) or name
        with self._lock:
            sign_in = self._signing
            if sign_in is None or sign_in.name != name:
                if name in self.names() and (known := self._signed_in(name)):
                    return {**known, "status": "already registered"}
                self._drop()  # One page at a time, because all of them report to one address.
                sign_in = self._start(name)
                opened = show(sign_in.page)
            else:
                opened = False
        call.stage = "waiting for the user to sign in"
        deadline = time.monotonic() + seconds
        while (outcome := sign_in.codex.sign_ins.get(sign_in.login_id)) is None:
            if sign_in is not self._signing:
                raise ToolError(f"The sign-in for {name} was replaced by another one.")
            if sign_in.connection.closed.is_set():
                outcome = {"error": "Codex stopped in the middle of it."}
                break
            left = deadline - time.monotonic()
            if left <= 0:
                return {
                    "account": name,
                    "status": "waiting for the user",
                    "page": sign_in.page,
                    "opened_in_browser": opened,
                    "next": "The user signs in on this page, on this computer, with the account "
                    "to add. Then call chatgpt_add_account with the same name again.",
                }
            call.sleep(min(0.2, left))
        with self._lock:
            if self._signing is sign_in:
                return self._finish(sign_in, outcome)
        return self._signed_in(name) or {"account": name, "status": "not registered"}

    def _start(self, name: str) -> _SignIn:
        folder, new = self._folder(name), name not in self.names()
        try:
            os.makedirs(self.settings.accounts_dir, mode=0o700, exist_ok=True)
            os.makedirs(folder, mode=0o700, exist_ok=True)
            config = os.path.join(folder, "config.toml")
            if not os.path.exists(config):
                with open(config, "w", encoding="utf-8") as handle:
                    handle.write(first_settings(self.settings.codex_home))
        except OSError as exc:
            raise ToolError(f"Can't write to {folder}: {exc.strerror}.") from None
        sign_in = _SignIn(name, self.get(name).codex if not new else self._codex(name), new)
        self._signing = sign_in
        try:
            sign_in.connection = sign_in.codex.connect()
            started = sign_in.connection.request("account/login/start", {"type": "chatgpt"}, 60)
            sign_in.login_id, page = str(started["loginId"]), str(started["authUrl"])
        except (RpcFailed, ToolError, KeyError) as exc:
            self._drop()
            raise ToolError(f"Codex could not start the sign-in: {exc}") from None
        # Codex's own switcher asks for this too. Without it the page goes on with whoever is
        # signed in to the browser, which is usually the account that is registered already.
        sign_in.page = page + ("&" if "?" in page else "?") + "prompt=select_account"
        return sign_in

    def _finish(self, sign_in: _SignIn, outcome: dict[str, Any]) -> dict[str, Any]:
        name, codex = sign_in.name, sign_in.codex
        if not outcome.get("success"):
            self._drop()
            raise ToolError(
                f"{name} was not registered. OpenAI's sign-in said: "
                f"{str(outcome.get('error') or 'nothing')[:600]}"
            )
        try:
            codex.forget_account()
            who = _identity(codex)
            for other in self.names():
                if other != name and _same(who, self._identity_of(other)):
                    raise ToolError(
                        f"That was the ChatGPT account already registered as {other}, so nothing "
                        "was added. On the sign-in page the user has to choose the other account."
                    )
            with open(os.path.join(self._folder(name), _MARK), "w", encoding="utf-8"):
                pass
        except (OSError, ToolError) as exc:
            try:
                codex.ask("account/logout", None, 20)
            except ToolError:
                pass  # The folder goes either way.
            codex.forget_account()
            self._drop()
            raise ToolError(str(exc)) from None
        self._signing = None
        if name not in self._open:
            self._open[name] = Account(name, codex)
        return {
            **(self._signed_in(name) or {"account": name}),
            "status": "registered",
            "next": f"Pass account={name} to pin a job to this account.",
        }

    def _drop(self) -> None:
        """Give up the open sign-in and leave nothing of a new account behind."""
        sign_in, self._signing = self._signing, None
        if sign_in is None:
            return
        if sign_in.new:
            sign_in.codex.close()
            _delete(self._folder(sign_in.name))
        elif sign_in.login_id:
            try:
                sign_in.codex.ask("account/login/cancel", {"loginId": sign_in.login_id}, 10)
            except ToolError:
                pass  # It is over already.

    def _signed_in(self, name: str) -> Optional[dict[str, Any]]:
        try:
            found = self.get(name).codex.account()
        except ToolError:
            return None
        return {"account": name, **describe(found)}

    def _identity_of(self, name: str) -> tuple[str, str]:
        try:
            return _identity(self.get(name).codex)
        except ToolError:
            return "", ""  # Signed out or out of reach, so there is nothing to compare.

    # -- signing out --

    def remove(self, name: str) -> dict[str, Any]:
        account = self.get(name)
        if account.name == DEFAULT:
            raise ToolError("default is the user's own Codex sign-in; `codex logout` ends it.")
        if any(run.status == "running" for run in account.runs.all_snapshot()):
            raise ToolError(f"{account.name} is still working. Wait for its job or stop it first.")
        with self._lock:
            if self._signing and self._signing.name == account.name:
                self._drop()
            try:
                account.codex.ask("account/logout", None, 20)
            except ToolError:
                pass  # Signed out already, or offline: the folder with the sign-in goes anyway.
            for run in account.runs.workspace_snapshot():
                if not run.done.is_set():
                    run.talk.connection.close()
            account.codex.close()
            self._open.pop(account.name, None)
            _delete(self._folder(account.name))
        save_limits(account.name, {"rateLimits": {}})
        return {"account": account.name, "status": "removed", "left": self.names()}

    def close(self) -> None:
        with self._lock:
            self._drop()
            for account in self._open.values():
                account.codex.close()


def describe(found: dict[str, Any]) -> dict[str, Any]:
    """Enough to tell accounts apart, without spelling the address out to the agent."""
    name, at, domain = str(found.get("email") or "").partition("@")
    facts: dict[str, Any] = {"plan": found.get("planType")}
    if at:
        facts["email"] = f"{name[:2]}…@{domain}"
    return facts


def _identity(codex: Codex) -> tuple[str, str]:
    """The address and the workspace: one address can have a personal plan and a company one."""
    email = str(codex.account().get("email") or "")
    try:
        return email, str(codex.limits(fresh=True).get("accountId") or "")
    except ToolError:
        return email, ""


def _same(one: tuple[str, str], other: tuple[str, str]) -> bool:
    known = one[1] and other[1]
    return bool(one[0]) and one[0] == other[0] and (not known or one[1] == other[1])


def _plain(name: str) -> str:
    """The name as its folder is called; case and accents must not make two of one."""
    plain = unicodedata.normalize("NFC", name.strip()).lower()
    if not re.fullmatch(r"\w[\w\-]{0,29}", plain):
        raise ToolError(
            f"{name!r} can't be an account's name. Use up to 30 letters, digits, - and _, such as "
            "work or second."
        )
    return plain


def _delete(folder: str) -> None:
    for _ in range(10):
        shutil.rmtree(folder, ignore_errors=True)
        if not os.path.exists(folder):
            return
        # Codex keeps Git packs here, and Windows doesn't delete a read-only file. It also lets go
        # of a stopped program's files a little later.
        for path, _, files in os.walk(folder):
            for name in files:
                try:
                    os.chmod(os.path.join(path, name), stat.S_IREAD | stat.S_IWRITE)
                except OSError:
                    pass
        time.sleep(0.3)
    raise ToolError(f"{folder} could not be deleted. The user can delete it by hand.")
