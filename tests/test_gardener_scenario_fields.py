"""Unit tests for how scenarios/gardener_state.py reports a run and a day: a field a newer gardener
added, with no value for a run written before it, is not a changed save; a value that changed, or
an added field that reads back with a value for an old run, still is.

The scenario imports gardener at module level, so these tests load it with a stand-in `gardener`
package (only the dataclass shapes matter here) and restore the environment it clears."""

import dataclasses
import importlib.util
import os
import sys
import types
import unittest
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "gates"))
import save_compat  # noqa: E402


@dataclasses.dataclass
class OldRun:
    """gardener v0.5.0's Run."""
    repo: str
    mode: str
    outcome: str
    timestamp: str
    gap_summary: Optional[str] = None
    exit_code: Optional[int] = None
    duration_ms: Optional[int] = None
    cost_usd: Optional[float] = None
    claude_session_id: Optional[str] = None
    id: Optional[int] = None
    run_uuid: Optional[str] = None
    device: Optional[str] = None


@dataclasses.dataclass
class NewRun(OldRun):
    """A later Run: provider routing and token accounting added columns, null for older runs."""
    provider: Optional[str] = None
    escalated_from: Optional[str] = None
    input_tokens: Optional[int] = None


@dataclasses.dataclass
class OldDay:
    day: str
    runs: int
    errors: int
    cost_usd: float = 0.0
    duration_ms: int = 0


@dataclasses.dataclass
class NewDay(OldDay):
    tokens: int = 0


def load_scenario():
    saved_env, saved_modules = dict(os.environ), dict(sys.modules)
    fake = types.ModuleType("gardener")
    for name in ("garden", "hub", "merge_allowlist", "notify", "overnight", "state"):
        setattr(fake, name, types.ModuleType(f"gardener.{name}"))
    sys.modules["gardener"] = fake
    try:
        spec = importlib.util.spec_from_file_location("gardener_state_under_test",
                                                      ROOT / "scenarios" / "gardener_state.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        os.environ.clear()
        os.environ.update(saved_env)
        sys.modules.clear()
        sys.modules.update(saved_modules)


scenario = load_scenario()

OLD = dict(repo="Org/epsilon", mode="tend", outcome="error", timestamp="2026-09-03T22:05:00+00:00",
           gap_summary="no dev-loop skill", exit_code=1, id=6, run_uuid="348d039c", device="phone")


def view(run):
    return {"saves": [{"name": "desk", "hub_store": {"runs": [scenario.run_dict(run)]}}]}


class RunFields(unittest.TestCase):
    def test_run_fields_are_the_baseline_runs_fields(self):
        self.assertEqual(scenario.RUN_FIELDS, tuple(f.name for f in dataclasses.fields(OldRun)))

    def test_an_added_field_null_for_an_old_run_passes(self):
        ok, why = save_compat.compare(view(OldRun(**OLD)), view(NewRun(**OLD)))
        self.assertTrue(ok, why)

    def test_a_baseline_field_that_is_null_is_still_reported(self):
        self.assertIn("cost_usd", scenario.run_dict(NewRun(**OLD)))
        self.assertIsNone(scenario.run_dict(NewRun(**OLD))["cost_usd"])

    def test_a_changed_value_still_fails(self):
        ok, why = save_compat.compare(view(OldRun(**OLD)), view(NewRun(**{**OLD, "exit_code": 0})))
        self.assertFalse(ok)
        self.assertIn("exit_code", why)

    def test_a_baseline_value_read_back_as_null_still_fails(self):
        ok, why = save_compat.compare(view(OldRun(**OLD)), view(NewRun(**{**OLD, "device": None})))
        self.assertFalse(ok)
        self.assertIn("device", why)

    def test_an_added_field_that_reads_back_with_a_value_for_an_old_run_fails(self):
        ok, why = save_compat.compare(view(OldRun(**OLD)), view(NewRun(**OLD, provider="anthropic")))
        self.assertFalse(ok)
        self.assertIn("provider", why)

    def test_a_removed_baseline_field_fails(self):
        @dataclasses.dataclass
        class Dropped:
            repo: str
            mode: str
            outcome: str
            timestamp: str

        old = OldRun(repo="r", mode="m", outcome="o", timestamp="t")
        ok, why = save_compat.compare(view(old), view(Dropped(repo="r", mode="m", outcome="o", timestamp="t")))
        self.assertFalse(ok)


class DayFields(unittest.TestCase):
    def test_a_day_reports_only_the_baseline_fields(self):
        new = NewDay(day="2026-09-01", runs=3, errors=1, cost_usd=1.5, duration_ms=10, tokens=0)
        old = OldDay(day="2026-09-01", runs=3, errors=1, cost_usd=1.5, duration_ms=10)
        self.assertEqual(scenario.pick(new, scenario.DAY_FIELDS), dataclasses.asdict(old))

    def test_a_changed_day_value_still_differs(self):
        new = NewDay(day="2026-09-01", runs=4, errors=1)
        old = OldDay(day="2026-09-01", runs=3, errors=1)
        self.assertNotEqual(scenario.pick(new, scenario.DAY_FIELDS), dataclasses.asdict(old))


if __name__ == "__main__":
    unittest.main()
