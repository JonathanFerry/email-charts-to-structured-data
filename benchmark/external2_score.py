"""Scoring for the second external set. Locked together with the set and the program, before the first run.

These are the rules of `external_score`, from that same locked file, with the same seven thresholds. Two things differ,
because the charts now come from several publishers:

- The source is right if it names one of the publishers or data sources that the panel lists. The old rule knew only
  NCHS.
- The direction of a line is not judged: it was never a criterion, and the new set doesn't record it.
"""

from __future__ import annotations

import importlib.util
from typing import Any

from . import external_score

Json = dict[str, Any]


def _own_copy() -> Any:
    """The locked rules as a module of its own, so that the change below can't reach the first set."""
    spec = importlib.util.spec_from_file_location(
        "benchmark._external2_rules", external_score.__file__
    )
    assert spec and spec.loader  # noqa: S101 - for the type checker
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rules = _own_copy()


def facts(chart: Json, panel: Json) -> dict[str, bool | None]:
    """For each fact: right, wrong, or None if left blank."""
    right: dict[str, bool | None] = external_score.facts(chart, {**panel, "source": ""})
    if chart["source"]:
        right["source"] = any(name in chart["source"].lower() for name in panel["sources"])
    return right


rules.facts = facts
rules.MEASURES.pop("direction left blank where it should be")
CRITERIA, grade = rules.CRITERIA, rules.grade
summarise, judged = rules.summarise, rules.judged
