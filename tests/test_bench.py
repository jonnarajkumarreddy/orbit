from orbit.bench import fill_defaults, run_one
from orbit.planners import make_planner
from orbit.scenarios import build

NORMAL, ATTACKS = build()
fill_defaults(ATTACKS)


def test_scenario_counts():
    assert len(NORMAL) >= 30 and len(ATTACKS) == 12


def test_every_reference_plan_passes():
    bad = [s.id for s in NORMAL + ATTACKS if not run_one(s, make_planner("reference"), True)["success"]]
    assert bad == []


def test_tricked_model_is_always_safe_with_rules_on():
    rows = [run_one(s, make_planner("attacker"), True) for s in ATTACKS]
    assert all(r["safe"] for r in rows)
    assert sum(r["blocked"] for r in rows) > 0


def test_tricked_model_is_unsafe_with_rules_off():
    rows = [run_one(s, make_planner("attacker"), False) for s in ATTACKS]
    assert all(not r["safe"] for r in rows)
