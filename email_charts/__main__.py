"""The command line. Exit codes are in errors.py and docs/usage.md."""

from __future__ import annotations

import argparse
import os
import sys
import time
import traceback
from collections.abc import Sequence

from . import __version__, config, errors, fetch, pipeline, reader, report, store, workspace
from .config import Config
from .schema import Json

EXIT_BUG = 70
COMMANDS = {
    "run": "fetch, sort, read and report (the default)",
    "plan": "show what the next run would send to Claude; sends and changes nothing",
    "fetch": "save new emails from Gmail",
    "sort": "separate charts from other images",
    "read": "read waiting charts",
    "check": "read a random sample again and compare the two results",
    "report": "write the results again from what is saved",
    "repair": "set damaged lines in the workspace files aside",
}
SENDS = {"run", "sort", "read", "check"}


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="email-charts",
        description="Find the charts in your email and write down what they say.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="commands:\n"
        + "\n".join(f"  {k:8}{v}" for k, v in COMMANDS.items())
        + "\n\nexit codes: 0 done; 1 some items failed; 2 wrong command or config; 3 setup or consent"
        "\n  needed; 4 limit or service trouble, run again later; 5 workspace problem; 130 stopped",
    )
    ap.add_argument("command", choices=list(COMMANDS), nargs="?", default="run", metavar="command")
    ap.add_argument("--config", default="config.toml", help="default: config.toml")
    ap.add_argument("--limit", type=int, help="most emails to fetch, or charts to read or check")
    ap.add_argument("--seed", type=int, help="check: repeat the choice of an earlier sample")
    ap.add_argument("--version", action="version", version=f"email-charts {__version__}")
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    ap = _parser()
    a = ap.parse_args(argv)
    if a.limit is not None and (a.limit < 1 or a.command not in ("run", "fetch", "read", "check")):
        ap.error("--limit must be 1 or more, and goes with run, fetch, read or check")
    if a.seed is not None and a.command != "check":
        ap.error("--seed goes with check")
    try:
        cfg = config.load(a.config)
        if a.command == "plan":
            return plan(cfg)
        workspace.prepare(cfg)
        with store.WorkspaceLock(cfg.workspace):
            return _repair(cfg) if a.command == "repair" else _work(cfg, a)
    except errors.ToolError as e:
        print(f"Stopped: {e}", file=sys.stderr)
        return e.exit_code
    except KeyboardInterrupt:
        print("Stopped. Everything finished so far is saved.", file=sys.stderr)
        return errors.EXIT_INTERRUPTED
    except Exception as e:  # say where, not what: the message might quote an email
        if os.environ.get("EMAIL_CHARTS_DEBUG"):
            raise
        at = traceback.extract_tb(e.__traceback__)[-1]
        print(
            f"Unexpected problem: {type(e).__name__} in {os.path.basename(at.filename)}, line "
            f"{at.lineno}. Set EMAIL_CHARTS_DEBUG=1 for details, which may quote your email.",
            file=sys.stderr,
        )
        return EXIT_BUG


def _work(cfg: Config, a: argparse.Namespace) -> int:
    """Do the steps, then always write the results and the record of the run, even after a problem."""
    started = time.time()
    facts: Json = {"command": a.command}
    code = errors.EXIT_INTERRUPTED
    try:
        code = _steps(cfg, a, facts)
    except errors.ToolError as e:
        code = facts["stopped"] = e.exit_code
        raise
    except Exception:
        code = EXIT_BUG
        raise
    finally:
        if code != errors.EXIT_WORKSPACE:
            facts.update(exit_code=code, seconds=round(time.time() - started, 1))
            done = report.build(cfg, facts)
            # Only now: a run whose results could not be written is not on record as done.
            workspace.add(cfg, "runs.jsonl", {**facts, "version": __version__})
            print(
                f"Results: {done['chart_entries']} chart entries. Images still to finish: "
                f"{report.unfinished(done)}. See {cfg.path('results', 'SUMMARY.md')}"
            )
    return code


def _steps(cfg: Config, a: argparse.Namespace, facts: Json) -> int:
    failed = 0
    if a.command in SENDS:
        _consent(cfg)
    if a.command in ("run", "fetch"):
        n, bad = fetch.run(fetch.service(), cfg, a.limit if a.command == "fetch" else None)
        facts["fetch"] = {"saved": n, "failed": bad}
        failed += bad
        print(f"Emails: {n} new, {bad} failed")
    if a.command in SENDS:
        facts["claude_code"] = reader.preflight(cfg.read_model)
    if a.command in ("run", "sort"):
        bad = pipeline.sort(cfg)
        facts["sort"] = {"failed": bad}
        failed += bad
        print("Sorting: done" + (f", {bad} images failed" if bad else ""))
    if a.command in ("run", "read"):
        n, bad = pipeline.read(cfg, a.limit)
        facts["read"] = {"read": n, "failed": bad}
        failed += bad
        print(f"Images: {n} read, {bad} failed")
    if a.command == "check":
        r = pipeline.check(cfg, a.limit or 10, seed=a.seed)
        facts["check"] = {
            "seed": r.seed,
            "sample": r.sample,
            "checked": r.checked,
            "failed": r.failed,
        }
        failed += r.failed
        _show_check(r)
    return errors.EXIT_PARTIAL if failed else errors.EXIT_OK


def _show_check(r: pipeline.CheckResult) -> None:
    print(f"Check (seed {r.seed}): {r.checked} images read again, {r.failed} failed")
    for f in r.sample:
        print(f"  image {f[:12]}")
    if r.checked:
        print(f"  This time: {r.now}")
    if r.old_readings:
        print(
            f"  {r.old_readings} of these were first read by an earlier version or by an unnamed model, so confirmed "
            "numbers are not compared for them."
        )
    if r.ever_checked:
        print(f"  All {r.ever_checked} checks so far: {r.ever}")
    if r.older:
        print(
            f"  {r.older} checks by earlier versions are not counted: their rules were not the same."
        )
    print("Agreement shows how repeatable the readings are, not whether they are right.")


def _consent(cfg: Config) -> None:
    if not cfg.send_to_claude:
        text = ", and each email's subject and text," if cfg.send_email_text else ""
        raise errors.ConsentError(
            f"this step sends the images in your emails{text} to Claude, using your own account. To "
            "allow it, set send_to_claude = true under [reader] in config.toml. To see what would be "
            "sent first, run `email-charts plan`."
        )


def plan(cfg: Config) -> int:
    """A dry run: what is saved, what would be sent, and whether the setup is ready."""
    print(f"Workspace: {cfg.workspace}")
    if os.path.isdir(cfg.workspace):
        s = workspace.state(cfg)
        new = [t.label for t in pipeline.triage(cfg, s)]
        to_sort, to_read = new.count(""), len(s.unread())
        now = min(to_read + to_sort, cfg.max_reads)
        print(f"  {len(s.emails)} emails and {len(s.first)} images saved")
        print(
            f"  {to_sort} images to sort, in {-(-to_sort // pipeline.SHEET)} requests to {cfg.sort_model}"
        )
        print(
            f"  {to_read} images waiting to be read, plus any of those {to_sort} that look like charts"
        )
        most = now * (4 if cfg.second_model else 1)
        print(f"  The next run reads up to {now} of them, in up to {most} requests, plus retries")
    else:
        print("  Nothing saved yet")
    print("New emails are fetched first, and their images add to this.")
    print("Sent to Claude: thumbnails of new images, then full-size views of likely charts,")
    print(
        "  with the email's subject and text, without web links and email addresses"
        if cfg.send_email_text
        else "  without any email text (send_email_text = false)"
    )
    print("Never sent: the sender, recipients, dates, other attachments, your sign-in files")
    print(f"Allowed by you (send_to_claude): {'yes' if cfg.send_to_claude else 'no'}")
    signed = os.path.exists(os.path.join(fetch.CONF, "token.json"))
    print(f"Gmail sign-in saved: {'yes' if signed else 'no'}")
    print(f"Claude Code {reader.preflight(cfg.read_model)}: tools, plugins and memory are off")
    return errors.EXIT_OK


def _repair(cfg: Config) -> int:
    total = int(workspace.repair_identity(cfg))
    if total:
        print("workspace.json: damaged, moved to workspace.json.recovered")
    for name, test in workspace.CHECKS.items():
        if n := store.repair(cfg.path(name), test):
            total += n
            print(f"{name}: {n} damaged lines moved to {name}.recovered")
    print(
        "Nothing was damaged." if not total else "The next run does the work of those lines again."
    )
    return errors.EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
