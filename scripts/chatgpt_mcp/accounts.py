"""The user's ChatGPT accounts side by side, each with a sign-in and a client of its own.

There are two ways to sign in, and an account keeps the one it was registered with:

- Through Codex, which keeps one sign-in per ``CODEX_HOME`` folder. The account called
  ``default`` is the one the user already has in Codex, and nothing about it changes. This file
  never sees a password or a token of these.
- Without Codex, in the browser. The usual sign-in for that is of the kind Codex uses, and only code
  work is left out (``backend.py``). The user can also choose the one OpenAI documents for other
  apps, which is enough for questions (``direct.py``). An account can have both. Then questions go
  the documented way.

Every account but ``default`` has a folder here. The caller can pin an account or authorize an
order for new jobs. Started jobs never move.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import threading
import time
import unicodedata
from typing import Any, Callable, Optional, Union

from . import sign_in as siwc
from .backend import FILE, WHAT, Backend, BackendSignIn
from .codex import Codex, NoCodex, NotSignedIn, RpcFailed, Settings, has_codex
from .direct import Direct
from .mcp_stdio import Call, ToolError
from .runs import Runs

DEFAULT = "default"
FIRST = "main"  # For a first account without Codex, when the user gave no name.
_MARK = "registered"  # Written once a sign-in worked, because a keychain leaves no file.
_MODELS_FOR_S = 300.0
_WITHOUT_CODEX = (FILE, siwc.FILE)


class Account:
    """One account and everything that belongs to it: client, limits, jobs and conversations.

    ``usual`` does everything the account can do. Without Codex, ``documented`` can be there for
    questions, next to it or alone.
    """

    def __init__(
        self, name: str, usual: Union[Codex, Backend], documented: Optional[Direct] = None
    ):
        self.name, self.usual, self.documented = name, usual, documented
        self.direct = documented is not None
        self.runs = Runs()
        self._models: dict[int, tuple[float, list[dict[str, Any]]]] = {}

    @property
    def client(self) -> Union[Codex, Direct]:
        """Who answers questions now."""
        other = self.documented
        if other is None or not other.keeper.read():
            return self.usual
        return other if other.signed_in() or not self.complete() else self.usual

    def complete(self) -> bool:
        """Whether the account is signed in for more than questions."""
        return not isinstance(self.usual, Backend) or self.usual.signed_in()

    def models(self, client: Union[Codex, Direct], fresh: bool = False) -> list[dict[str, Any]]:
        read_at, models = self._models.get(id(client), (0.0, []))
        if fresh or not models or time.monotonic() - read_at > _MODELS_FOR_S:
            client.account()
            models = client.models()
            self._models[id(client)] = (time.monotonic(), models)
        return models

    def close(self) -> None:
        self.usual.close()
        if self.documented:
            self.documented.close()


class _CodexSignIn:
    """A sign-in page that Codex opened and the user has not finished yet."""

    def __init__(self, codex: Codex):
        self.codex = codex
        self.login_id = ""
        try:
            self._connection = codex.connect()
            started = self._connection.request("account/login/start", {"type": "chatgpt"}, 60)
            self.login_id, page = str(started["loginId"]), str(started["authUrl"])
        except (RpcFailed, KeyError) as exc:
            raise ToolError(f"Codex could not start the sign-in: {exc}") from None
        # Codex's own switcher asks for this too. Without it the page goes on with whoever is
        # signed in to the browser, which is usually the account that is registered already.
        self.page = page + ("&" if "?" in page else "?") + "prompt=select_account"

    def ended(self) -> Optional[dict[str, Any]]:
        outcome = self.codex.sign_ins.get(self.login_id)
        if outcome is None and self._connection.closed.is_set():
            return {"error": "Codex stopped in the middle of it."}
        return outcome

    def cancel(self) -> None:
        try:
            self.codex.ask("account/login/cancel", {"loginId": self.login_id}, 10)
        except ToolError:
            pass  # It is over already.


class _Attempt:
    """The one sign-in page that is open now."""

    def __init__(self, name: str, account: Account, new: bool, official: bool):
        self.name, self.account, self.new, self.official = name, account, new, official
        self.page: Union[_CodexSignIn, siwc.BrowserSignIn, None] = None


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
        self._signing: Optional[_Attempt] = None
        self._lock = threading.RLock()

    # -- looking up --

    def names(self) -> list[str]:
        """All accounts, the user's own Codex sign-in first."""
        try:
            found = sorted(os.listdir(self.settings.accounts_dir))
        except OSError:
            found = []
        # The second one after `codex login` in a terminal, the third one without Codex.
        marks = (_MARK, "auth.json", *_WITHOUT_CODEX)
        others = [
            name
            for name in (unicodedata.normalize("NFC", entry) for entry in found)
            if name != DEFAULT
            and any(os.path.isfile(os.path.join(self._folder(name), mark)) for mark in marks)
        ]
        return others if others and not has_codex(self.settings) else [DEFAULT, *others]

    def several(self) -> bool:
        return len(self.names()) > 1

    def get(self, name: Optional[str] = None) -> Account:
        asked = _plain(name) if name and name.strip() else self.unnamed()
        wanted = self._registered(asked)
        if wanted is None:
            raise ToolError(
                f"No account is called {asked!r}. Registered: {', '.join(self.names())}. "
                "chatgpt_add_account registers another one when the user asks for it."
            )
        with self._lock:
            account = self._open.get(wanted)
            if account is None or account.direct != self._is_direct(wanted):
                account = self._open[wanted] = self._account(wanted, self._is_direct(wanted))
            return account

    def _account(self, name: str, direct: bool) -> Account:
        folder = self._folder(name)
        if direct:
            about = (self.settings, name, folder)
            return Account(name, Backend(*about), Direct(*about))
        return Account(name, Codex(self.settings, name, "" if name == DEFAULT else folder))

    def unnamed(self) -> str:
        """The account for a call that names none: Codex's own, or the first one without Codex.

        The second is only for a computer where Codex is missing or signed out. A limit that is
        used up, or any other trouble with ``default``, never leads to another account.
        """
        names = self.names()
        direct = [name for name in names if self._is_direct(name)]
        if not direct:
            return DEFAULT
        if DEFAULT in names:
            try:
                self.get(DEFAULT).client.account()
                return DEFAULT
            except (NoCodex, NotSignedIn):
                pass
            except ToolError:
                return DEFAULT
        return min(direct, key=self._registered_at)

    def _registered_at(self, name: str) -> float:
        account = self.get(name)
        found = [
            client.keeper.read().get("registered_at")
            for client in (account.usual, account.documented)
            if isinstance(client, Direct)
        ]
        return min((t for t in found if isinstance(t, (int, float))), default=time.time())

    def pool(self, order: list[str]) -> list[Account]:
        """Resolve the entire explicit list before routing anything. Never discover alternates."""
        accounts = [self.get(_plain(name)) for name in order]
        if len(set(accounts)) != len(accounts):
            raise ToolError("Each account in the account order must be different.")
        for account in accounts:
            if account.direct:
                raise ToolError(
                    "The account order takes only accounts signed in through Codex. "
                    f"{account.name} works without it."
                )
        return accounts

    def _registered(self, plain: str) -> Optional[str]:
        """The name as its folder spells it: one made in a terminal can have capitals."""
        if plain == DEFAULT and DEFAULT not in self.names():
            return None
        return next((name for name in self.names() if name.lower() == plain), None)

    def opened(self) -> list[Account]:
        with self._lock:
            return list(self._open.values())

    def _folder(self, name: str) -> str:
        return os.path.join(self.settings.accounts_dir, name)

    def _is_direct(self, name: str) -> bool:
        places = [os.path.join(self._folder(name), file) for file in _WITHOUT_CODEX]
        return name != DEFAULT and any(os.path.isfile(place) for place in places)

    # -- signing in --

    def add(
        self,
        name: str,
        show: Callable[[str], bool],
        seconds: float,
        call: Call,
        without_codex: Optional[bool] = None,
        official: Optional[bool] = None,
    ) -> Any:
        """Open OpenAI's sign-in page for ``name`` and wait until the user is through.

        ``official`` chooses the sign-in that OpenAI documents, which does without Codex.
        """
        if official:
            if without_codex is False:
                raise ToolError("official=true signs in without Codex. Leave without_codex out.")
            without_codex = True
        direct = not has_codex(self.settings) if without_codex is None else without_codex
        if not name.strip() and not direct:
            raise ToolError("Give the account a short name, such as work or second.")
        name = _plain(name) if name.strip() else FIRST
        if name == DEFAULT:
            raise ToolError(
                "default always means the sign-in that Codex itself has; `codex login` in a "
                "terminal changes it. Pick another name."
            )
        known = self._registered(name)
        if known is not None:
            name = known
            if without_codex is not None and without_codex != self._is_direct(name):
                way = "without" if self._is_direct(name) else "through"
                raise ToolError(
                    f"{name} is registered {way} Codex. Pick another name, or remove {name} first."
                )
            direct = self._is_direct(name)
        with self._lock:
            attempt = self._signing
            # A call that only goes on waiting may have left ``official`` out.
            if (
                attempt is None
                or attempt.name != name
                or attempt.official != (attempt.official if official is None else official)
            ):
                if known is not None and (facts := self._signed_in(name, bool(official))):
                    return {**facts, "status": "already registered"}
                self._drop()  # One page at a time, because all of them report to one address.
                attempt = self._start(name, direct, known is None, bool(official))
                opened = show(attempt.page.page)
            else:
                opened = False
        call.stage = "waiting for the user to sign in"
        deadline = time.monotonic() + seconds
        while (outcome := attempt.page.ended()) is None:
            if attempt is not self._signing:
                raise ToolError(f"The sign-in for {name} was replaced by another one.")
            left = deadline - time.monotonic()
            if left <= 0:
                return {
                    "account": name,
                    "status": "waiting for the user",
                    "page": attempt.page.page,
                    "opened_in_browser": opened,
                    "next": "The user signs in on this page, on this computer, with the account "
                    f"to add.{'' if attempt.official else ' The page calls itself Codex.'} Then "
                    "call chatgpt_add_account with the same name again.",
                }
            call.sleep(min(0.2, left))
        with self._lock:
            if self._signing is attempt:
                return self._finish(attempt, outcome)
        facts = self._signed_in(name, attempt.official)
        return facts or {"account": name, "status": "not registered"}

    def _start(self, name: str, direct: bool, new: bool, official: bool) -> _Attempt:
        folder = self._folder(name)
        try:
            os.makedirs(self.settings.accounts_dir, mode=0o700, exist_ok=True)
            os.makedirs(folder, mode=0o700, exist_ok=True)
            config = os.path.join(folder, "config.toml")
            if not direct and not os.path.exists(config):
                with open(config, "w", encoding="utf-8") as handle:
                    handle.write(first_settings(self.settings.codex_home))
        except OSError as exc:
            raise ToolError(f"Can't write to {folder}: {exc.strerror}.") from None
        account = self._account(name, direct) if new else self.get(name)
        attempt = self._signing = _Attempt(name, account, new, official)
        try:
            attempt.page = self._page(account, official)
        except OSError as exc:
            self._drop()
            raise ToolError(f"The sign-in could not be prepared: {exc.strerror}.") from None
        except ToolError:
            self._drop()
            raise
        return attempt

    def _page(self, account: Account, official: bool) -> Union[_CodexSignIn, siwc.BrowserSignIn]:
        usual, documented = account.usual, account.documented
        if isinstance(usual, Codex) or documented is None:
            return _CodexSignIn(usual)
        email = _email_of(account)
        if official:
            return siwc.PlanSignIn(
                documented.keeper, siwc.host_id(self.settings.accounts_dir), email
            )
        return BackendSignIn(usual.keeper, email)

    def _finish(self, attempt: _Attempt, outcome: dict[str, Any]) -> dict[str, Any]:
        name, client = attempt.name, attempt.account.usual
        if not outcome.get("success"):
            self._drop()
            how = "was not registered" if attempt.new else "was not signed in"
            raise ToolError(
                f"{name} {how}. OpenAI's sign-in said: "
                f"{str(outcome.get('error') or 'nothing')[:600]}"
            )
        if isinstance(client, Direct):
            return self._finish_direct(attempt)
        try:
            client.forget_account()
            who = _identity(client)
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
                client.ask("account/logout", None, 20)
            except ToolError:
                pass  # The folder goes either way.
            client.forget_account()
            self._drop()
            raise ToolError(str(exc)) from None
        self._signing = None
        if name not in self._open:
            self._open[name] = attempt.account
        return {
            **(self._signed_in(name) or {"account": name}),
            "status": "registered",
            "next": f"Pass account={name} to pin a job to this account.",
        }

    def _finish_direct(self, attempt: _Attempt) -> dict[str, Any]:
        """The sign-in saved itself, so that it holds even when nobody asks for it again."""
        name, account = attempt.name, self.get(attempt.name)
        self._signing = None
        attempt.page.cancel()
        facts = {
            **(self._signed_in(name, attempt.official) or {"account": name}),
            "status": "registered",
            "works_with": "everything here but code reviews and code tasks, which need Codex",
            "next": "Tell the user that what they do from here now uses their ChatGPT plan, and "
            f"that {siwc.USAGE_PAGE} shows how much.",
        }
        if not account.complete():
            facts["works_with"] = "questions (also with pictures, text files and web) and decisions"
            facts["not_included"] = (
                f"{WHAT}. If the user wants them, chatgpt_add_account with name={name} and "
                "official=false adds them."
            )
        if self.unnamed() != name:
            facts["next"] += f" Pass account={name} to use this account."
        email = _email_of(account)
        twins = [
            other
            for other in self.names()
            if other != name and self._is_direct(other) and _email_of(self.get(other)) == email
        ]
        if email and twins:
            # The documented sign-in doesn't tell two workspaces of one address apart, so both may
            # stay.
            facts["note"] = (
                f"{', '.join(twins)} has the same e-mail address. That is right for a second "
                "workspace. Otherwise the user can remove one of them."
            )
        return facts

    def _drop(self) -> None:
        """Give up the open sign-in and leave nothing of a new account behind."""
        attempt, self._signing = self._signing, None
        if attempt is None:
            return
        if isinstance(attempt.page, siwc.BrowserSignIn):
            attempt.page.cancel()
            if (attempt.page.ended() or {}).get("success"):
                return  # It worked a moment ago, and only nobody had asked yet.
        if attempt.new:
            attempt.account.close()
            _delete(self._folder(attempt.name))
        elif isinstance(attempt.page, _CodexSignIn):
            attempt.page.cancel()

    def _signed_in(self, name: str, official: bool = False) -> Optional[dict[str, Any]]:
        try:
            account = self.get(name)
            found = ((official and account.documented) or account.usual).account()
        except ToolError:
            return None
        return {"account": name, **describe(found)}

    def _identity_of(self, name: str) -> tuple[str, str]:
        client = self.get(name).client
        if isinstance(client, Direct):
            return "", ""  # The same person may want Codex for the rest, so it is no double.
        try:
            return _identity(client)
        except ToolError:
            return "", ""  # Signed out or out of reach, so there is nothing to compare.

    # -- signing out --

    def remove(self, name: str) -> dict[str, Any]:
        account = self.get(name)
        if account.name == DEFAULT:
            raise ToolError("default is the user's own Codex sign-in; `codex logout` ends it.")
        if account.runs.has_running():
            raise ToolError(f"{account.name} is still working. Wait for its job or stop it first.")
        facts: dict[str, Any] = {"account": account.name, "status": "removed"}
        with self._lock:
            if self._signing and self._signing.name == account.name:
                self._drop()
            if isinstance(account.usual, Direct) and account.documented:
                if account.documented.keeper.read():
                    facts["next"] = (
                        "ChatGPT still lists this app under Settings > Security and login. The "
                        "user can disconnect it there."
                    )
                both = (account.usual, account.documented)
                if not all([client.keeper.sign_out() for client in both]):
                    facts["warning"] = "OpenAI did not confirm that the sign-in ended."
            else:
                try:
                    account.usual.ask("account/logout", None, 20)
                except ToolError:
                    pass  # Signed out already, or offline: the folder goes anyway.
            account.close()
            self._open.pop(account.name, None)
            _delete(self._folder(account.name))
        return {**facts, "left": self.names()}

    def close(self) -> None:
        with self._lock:
            self._drop()
            for account in self._open.values():
                account.close()


def describe(found: dict[str, Any]) -> dict[str, Any]:
    """Enough to tell accounts apart, without spelling the address out to the agent."""
    name, at, domain = str(found.get("email") or "").partition("@")
    facts: dict[str, Any] = {"plan": found["planType"]} if "planType" in found else {}
    if at:
        facts["email"] = f"{name[:2]}…@{domain}"
    return facts


def _email_of(account: Account) -> str:
    """Whose account this is, as far as its sign-ins without Codex say."""
    for client in (account.documented, account.usual):
        if isinstance(client, Direct) and (email := client.keeper.read().get("email")):
            return str(email)
    return ""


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
