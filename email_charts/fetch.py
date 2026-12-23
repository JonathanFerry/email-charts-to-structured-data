"""Download matching emails from Gmail, read-only. Emails already saved are skipped."""

from __future__ import annotations

import base64
import codecs
import email
import email.policy
import hashlib
import json
import os
import random
import re
import sys
from collections.abc import Callable, Iterator
from typing import Any

from . import __version__, mailtext, store, workspace
from .config import Config
from .errors import LimitError, ServiceError, SignInError, WorkspaceError
from .schema import Json

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]  # cannot send, change or delete
CONF = os.path.expanduser("~/.config/email-charts")
RETRIES = 5  # Google's library waits longer after each try, with some randomness
IN_A_ROW = 5  # this many failures in a row is a service problem, not a problem with one email
_PICTURE = re.compile(r"(?i)\.(png|jpe?g|jfif|gif|webp|bmp|tiff?)$")
_STARTS = ((b"\x89PNG", "png"), (b"\xff\xd8\xff", "jpeg"), (b"GIF8", "gif"))


# --- Sign-in --------------------------------------------------------------------------------------
def _private(path: str) -> None:
    """Close a sign-in file to other accounts on this computer."""
    if os.name == "posix" and os.stat(path).st_mode & 0o077:
        os.chmod(path, 0o600)


def _saved(path: str) -> Any:
    """The saved sign-in, unless it is missing, damaged or allows more than reading."""
    from google.oauth2.credentials import Credentials

    try:
        _private(path)
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if data.get("scopes") != SCOPES:
            return None
        return Credentials.from_authorized_user_info(data, SCOPES)
    except (OSError, ValueError, AttributeError):
        return None


def service() -> Any:
    from google.auth.exceptions import RefreshError, TransportError
    from google.auth.transport.requests import Request
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    os.makedirs(CONF, mode=0o700, exist_ok=True)
    token, client = os.path.join(CONF, "token.json"), os.path.join(CONF, "client.json")
    creds = _saved(token)
    if creds and not creds.valid and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError:
            creds = None  # expired or withdrawn: sign in again
        except TransportError:
            raise ServiceError("cannot reach Google. Check the connection and try again.") from None
    if not creds or not creds.valid:
        if not os.path.exists(client):
            raise SignInError(f'{client} is missing. See "Set up Gmail" in docs/setup.md.')
        if not sys.stdin or not sys.stdin.isatty():
            raise SignInError("Google sign-in is needed. Run `email-charts fetch` in a terminal.")
        _private(client)
        try:
            flow = InstalledAppFlow.from_client_secrets_file(client, SCOPES)
            creds = flow.run_local_server(port=0, timeout_seconds=300)
        except Exception as e:
            raise SignInError(f"Google sign-in did not finish ({type(e).__name__})") from None
        if set(creds.granted_scopes or SCOPES) != set(SCOPES):
            raise SignInError("Google granted something other than read-only access; not using it")
    store.write(token, creds.to_json())  # created closed to others, and replaced in one step
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


# --- Gmail ----------------------------------------------------------------------------------------
def _stopper(e: Exception) -> Exception | None:
    """The error to stop the run with, if this one means that no other request will work either."""
    status = getattr(getattr(e, "resp", None), "status", None)
    if type(e).__name__ == "RefreshError" or str(status) == "401":
        return SignInError("Google ended the sign-in. Run this again to sign in.")
    if str(status) in ("403", "429"):
        return LimitError(f"Gmail refused the request ({status}): over its limit, or not allowed")
    return None


def _ask(request: Any) -> Json:
    """A request the whole run depends on."""
    try:
        answer: Json = request.execute(num_retries=RETRIES)
        return answer
    except Exception as e:
        why = f"Gmail did not answer ({type(e).__name__}). Try again later."
        raise (_stopper(e) or ServiceError(why)) from None


def list_ids(svc: Any, query: str) -> Iterator[str]:
    token = None
    while True:
        r = _ask(svc.users().messages().list(userId="me", q=query, maxResults=500, pageToken=token))
        yield from (m["id"] for m in r.get("messages", []))
        token = r.get("nextPageToken")
        if not token:
            return


def _claim(svc: Any, cfg: Config, known: list[str]) -> str:
    """Refuse to mix two accounts in one workspace."""
    address = str(_ask(svc.users().getProfile(userId="me")).get("emailAddress", ""))
    if not address:
        raise ServiceError("Gmail did not say which account this is")
    if known and not workspace.identity(cfg):  # made before 0.2: does this account have its emails?
        for i in known[-5:]:
            try:
                svc.users().messages().get(userId="me", id=i, format="minimal").execute(
                    num_retries=RETRIES
                )
                break
            except Exception as e:
                if str(getattr(getattr(e, "resp", None), "status", None)) != "404":
                    why = f"Gmail did not answer ({type(e).__name__}). Try again later."
                    raise (_stopper(e) or ServiceError(why)) from None
        else:
            raise WorkspaceError(
                "none of this workspace's latest emails are in this Gmail account. Use another "
                "workspace folder for this account."
            )
    return workspace.claim(cfg, address)


# --- Emails ---------------------------------------------------------------------------------------
def _decode(part: Any, data: bytes) -> str:
    cs = part.get_content_charset() or "utf-8"
    try:
        codecs.lookup(cs)
        return data.decode(cs, "replace")
    except (LookupError, UnicodeError, ValueError):
        return data.decode("utf-8", "replace")


def _tolerant(get: Callable[[], object]) -> str:
    """A header, or "" if Python's email library can't make sense of it."""
    try:
        return str(get() or "")
    except Exception:
        return ""


def _picture_kind(name: str, data: bytes) -> str:
    """Some mail programs attach pictures without saying what they are."""
    if m := _PICTURE.search(name):
        return "image/" + m[1].lower()
    return next(("image/" + kind for start, kind in _STARTS if data.startswith(start)), "")


def _intact(path: str, sha: str) -> bool:
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest() == sha
    except OSError:
        return False


def parse(raw: bytes, img_dir: str) -> Json:
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    images: list[Json] = []
    text, html = "", ""
    for part in msg.walk():
        if part.is_multipart():
            continue
        payload = part.get_payload(decode=True)
        kind, data = part.get_content_type(), payload if isinstance(payload, bytes) else b""
        named = _tolerant(part.get_filename)
        if kind == "application/octet-stream":
            kind = _picture_kind(named, data) or kind
        if kind.startswith("image/") and data:
            sha = hashlib.sha256(data).hexdigest()
            # Named by content, never by the sender's file name.
            name = sha + "." + (re.sub(r"[^a-z0-9]", "", kind.split("/")[1].lower())[:10] or "img")
            path = os.path.join(img_dir, name)
            if not _intact(path, sha):
                store.write(path, data)
            images.append({"file": name, "sha256": sha, "bytes": len(data)})
        elif kind == "text/plain" and not named:
            text += _decode(part, data)
        elif kind == "text/html" and not named:
            html += _decode(part, data)
    return {
        "from": _tolerant(lambda: msg.get("From")),
        "subject": _tolerant(lambda: msg.get("Subject")),
        "text": text,
        "html": html,
        "images": images,
        "linked_images": mailtext.pictures_elsewhere(html),
    }


def _damaged(cfg: Config, emails: list[Json]) -> list[str]:
    """Saved emails with a picture that is missing or cut off, or that this version may parse better."""
    out = []
    for e in emails:
        whole = all(_intact(cfg.path("images", im["file"]), im["sha256"]) for im in e["images"])
        if not whole or e.get("unparsed") not in (None, __version__):
            out.append(e["id"])
    return out


def run(svc: Any, cfg: Config, limit: int | None = None) -> tuple[int, int]:
    """Save new emails. Returns how many were saved and how many failed; failed ones are tried again."""
    saved = {r["id"]: r for r in workspace.rows(cfg, "emails.jsonl")}
    if remark := _claim(svc, cfg, list(saved)):
        print(" ", remark)
    again = _damaged(cfg, list(saved.values()))
    new = [i for i in dict.fromkeys(list_ids(svc, cfg.query)) if i not in saved]
    todo = [*again, *new[:limit]]
    random.shuffle(todo)  # so a few that always fail can't stand in front of the rest on every run
    ok = failed = in_a_row = 0
    for i in todo:
        try:
            request = svc.users().messages().get(userId="me", id=i, format="raw")
            m = request.execute(num_retries=RETRIES)
            raw, when = base64.urlsafe_b64decode(m["raw"] + "=="), int(m["internalDate"])
            when = min(max(when, 0), workspace.LAST_DATE)  # a sender can claim any date
        except Exception as e:
            if stop := _stopper(e):
                raise stop from None
            failed += 1
            print(f"  could not save email {i}: {type(e).__name__}")
            in_a_row += i not in saved  # one deleted from Gmail says nothing about the service
            if in_a_row == IN_A_ROW:
                raise ServiceError(f"{IN_A_ROW} emails in a row failed. Try again later.") from None
            continue
        in_a_row = 0
        row = {"id": i, "date_ms": when, **_parsed(raw, cfg)}
        if row.get("unparsed"):
            failed += 1
            print(f"  email {i} is too malformed to read; it is counted in the summary")
        else:
            ok += i not in saved
        if i not in saved or saved[i].get("unparsed"):
            workspace.add(cfg, "emails.jsonl", row)
    if len(new) > len(new[:limit]):
        print(f"  {len(new) - len(new[:limit])} more emails match; run again to save them")
    return ok, failed


def _parsed(raw: bytes, cfg: Config) -> Json:
    try:
        return parse(raw, cfg.path("images"))
    except WorkspaceError:
        raise
    except OSError as e:  # the disk, not the email
        raise WorkspaceError(f"cannot save images: {type(e).__name__}") from e
    except Exception:  # an email that breaks the parser must not block the others
        empty = dict.fromkeys(("from", "subject", "text", "html"), "")
        return {**empty, "images": [], "linked_images": 0, "unparsed": __version__}
