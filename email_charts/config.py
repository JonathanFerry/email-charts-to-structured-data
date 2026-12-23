"""Read and check config.toml. Every mistake is reported before anything runs."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import tomllib
from dataclasses import asdict, dataclass

from .errors import ConfigError

__all__ = ["Config", "ConfigError", "load"]


@dataclass
class Config:
    senders: list[str]
    after: str
    workspace: str
    sort_model: str = "haiku"
    read_model: str = "opus"
    second_model: str = "sonnet"
    max_reads: int = 25
    parallel: int = 3
    send_to_claude: bool = False
    send_email_text: bool = True

    def path(self, *parts: str) -> str:
        return os.path.join(self.workspace, *parts)

    @property
    def query(self) -> str:
        return "{" + " ".join(f"from:{s}" for s in self.senders) + "} after:" + self.after

    @property
    def identity(self) -> str:
        """A short code that changes when a setting that can change results does."""
        keep = {
            k: v
            for k, v in asdict(self).items()
            if k not in ("workspace", "parallel", "max_reads", "send_to_claude")
        }
        return hashlib.sha256(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:12]


_TOP = {"senders", "after", "workspace"}
_READER = {
    "sort_model",
    "read_model",
    "second_model",
    "max_reads",
    "parallel",
    "send_to_claude",
    "send_email_text",
}


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise ConfigError(message)


def load(path: str) -> Config:
    try:
        with open(path, "rb") as fh:
            d = tomllib.load(fh)
    except FileNotFoundError:
        raise ConfigError(
            f"{path} not found. Copy config.example.toml to config.toml and edit it."
        ) from None
    except OSError as e:
        raise ConfigError(f"cannot read {path}: {type(e).__name__}") from e
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ConfigError(f"{path} is not valid: {e}") from e
    r = d.pop("reader", {})
    _need(isinstance(r, dict), "[reader] must be a section, not a single value")
    extra = (set(d) - _TOP) | (set(r) - _READER)
    _need(not extra, f"unknown setting: {', '.join(sorted(extra))}")

    senders = d.get("senders")
    # Strict on purpose: these go into a Gmail search, where a stray word would widen it.
    _need(
        isinstance(senders, list)
        and bool(senders)
        and all(
            isinstance(s, str) and re.fullmatch(r"[A-Za-z0-9_.+-]*@?[\w-]+(\.[\w-]+)+", s, re.ASCII)
            for s in senders
        ),
        "senders must be a list of email addresses or domains",
    )
    after = d.get("after")
    try:
        datetime.datetime.strptime(after or "", "%Y/%m/%d")
    except (TypeError, ValueError):
        raise ConfigError('after must look like "2026/01/31"') from None
    workspace = d.get("workspace", "workspace")
    _need(isinstance(workspace, str) and bool(workspace.strip()), "workspace must be a folder name")

    for k, top in (("max_reads", 10000), ("parallel", 8)):
        if k in r:
            _need(
                type(r[k]) is int and 1 <= r[k] <= top,
                f"{k} must be a whole number from 1 to {top}",
            )
    for k in ("send_to_claude", "send_email_text"):
        if k in r:
            _need(type(r[k]) is bool, f"{k} must be true or false")
    for k in ("sort_model", "read_model", "second_model"):
        if k in r and not (k == "second_model" and r[k] == ""):
            _need(
                isinstance(r[k], str) and bool(re.fullmatch(r"[A-Za-z0-9][\w.-]*", r[k], re.ASCII)),
                f"{k} is not a model name",
            )
    folder = os.path.abspath(
        os.path.join(os.path.dirname(os.path.abspath(path)), os.path.expanduser(workspace))
    )
    _need(
        os.path.dirname(folder) != folder and folder != os.path.abspath(os.path.expanduser("~")),
        "workspace must be a folder of its own, not your home folder or the whole disk",
    )
    cfg = Config(list(senders or []), str(after), folder, **r)
    _need(
        cfg.second_model != cfg.read_model,
        "second_model must be a different model from read_model: the same model twice proves little. "
        'Use "" to read each chart once',
    )
    return cfg
