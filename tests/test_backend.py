"""
Rail Nexus - Backend Automated Test Suite
Verifies priority calculation, baseline conflict detection, OR-Tools CP-SAT convergence,
hard constraint satisfaction (zero train collisions), explainability generation,
and emergency re-optimization diffing.
"""

import pytest
import sys
import os

# Add backend directory to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

from models import PriorityWeights, Department, TaskStatus, MaintenanceTask
from synthetic_data import (
    get_default_sections,
    get_default_trains,
    get_default_crews,
    get_default_resources,
    get_default_tasks,
)
from priority_engine import calculate_priority_score
from baseline_scheduler import run_baseline_schedule
from optimizer import RailNexusOptimizer
from explainability import generate_task_explanations


def test_priority_engine():
    tasks = get_default_tasks()
    t = tasks[0]  # ENG-101
    weights = PriorityWeights(criticality=0.5, urgency=0.3, asset_impact=0.2)
    score, category, breakdown, rationale = calculate_priority_score(t, weights)

    assert 1.0 <= score <= 10.0
    assert category in ["CRITICAL / SAFETY-MANDATE", "HIGH PRIORITY", "MEDIUM PRIORITY", "LOW / ROUTINE"]
    assert "criticality_points" in breakdown
    assert len(rationale) > 20


def test_baseline_has_conflicts():
    tasks = get_default_tasks()
    trains = get_default_trains()
    blocks, metrics, conflicts = run_baseline_schedule(tasks, trains, safety_buffer_minutes=20)

    # Conventional uncoordinated schedule should have train conflicts (e.g. Vande Bharat / Rajdhani)
    assert metrics.train_conflicts > 0
    assert len(conflicts) > 0
    assert metrics.estimated_passenger_delay_minutes > 0
    assert metrics.joint_blocks_count == 0


def test_optimizer_zero_conflicts():
    sections = get_default_sections()
    trains = get_default_trains()
    crews = get_default_crews()
    resources = get_default_resources()
    tasks = get_default_tasks()

    optimizer = RailNexusOptimizer(sections, trains, crews, resources, safety_buffer_minutes=20)
    blocks, updated_tasks, comparison, diff, metadata = optimizer.optimize(tasks)

    assert len(blocks) > 0
    assert metadata["solver_status"] in ("OPTIMAL", "FEASIBLE")

    # Verify hard constraint: ZERO train conflicts in optimized schedule
    assert comparison.optimized.train_conflicts == 0
    assert comparison.conflicts_eliminated > 0

    # Verify joint blocks are created (co-locating compatible departments)
    assert comparison.optimized.joint_blocks_count > 0
    assert comparison.optimized.joint_hours_saved > 0

    # Verify crew disjointness: no crew assigned to overlapping tasks
    crew_time_slots = {}
    for t in updated_tasks:
        if t.scheduled_start_minute is not None and t.scheduled_end_minute is not None:
            crew_time_slots.setdefault(t.crew_id, []).append((t.scheduled_start_minute, t.scheduled_end_minute, t.id))

    for cid, slots in crew_time_slots.items():
        sorted_slots = sorted(slots, key=lambda x: x[0])
        for i in range(len(sorted_slots) - 1):
            assert sorted_slots[i][1] <= sorted_slots[i + 1][0], f"Crew {cid} double-booked: {sorted_slots[i]} overlaps {sorted_slots[i+1]}!"


def test_explainability():
    sections = get_default_sections()
    trains = get_default_trains()
    crews = {c.id: c for c in get_default_crews()}
    resources = {r.id: r for r in get_default_resources()}
    tasks = get_default_tasks()

    optimizer = RailNexusOptimizer(sections, trains, list(crews.values()), list(resources.values()))
    blocks, updated_tasks, _, _, _ = optimizer.optimize(tasks)

    explanations = generate_task_explanations(updated_tasks, blocks, trains, crews, resources)
    for tid, exp in explanations.items():
        assert exp.priority_score > 0
        assert len(exp.slot_selection_rationale) > 20
        assert len(exp.constraints_satisfied) >= 2


def test_emergency_injection_and_reoptimization():
    sections = get_default_sections()
    trains = get_default_trains()
    crews = get_default_crews()
    resources = get_default_resources()
    tasks = get_default_tasks()

    optimizer = RailNexusOptimizer(sections, trains, crews, resources)
    initial_blocks, initial_tasks, _, _, _ = optimizer.optimize(tasks)

    # Inject emergency rail fracture task
    emg_task = MaintenanceTask(
        id="EMG-TEST-001",
        title="EMERGENCY: Ultrasonic Rail Defect Broken Rail on GZB-ALJN",
        department=Department.ENGINEERING,
        section_id="SEC-GZB-ALJN",
        duration_hours=2.0,
        criticality=10.0,
        urgency=10.0,
        asset_impact=10.0,
        crew_id="CREW-ENG-02",
        resource_id="RES-USFD-03",
        power_block_required=False,
        traffic_block_required=True,
        is_emergency=True,
        status=TaskStatus.EMERGENCY,
    )

    tasks_with_emg = [emg_task] + tasks
    new_blocks, new_tasks, comparison, diff, metadata = optimizer.optimize(
        tasks=tasks_with_emg,
        previous_schedule=initial_blocks,
        emergency_reason="Emergency Broken Rail on GZB-ALJN",
    )

    # Emergency task MUST be scheduled
    emg_result = next(t for t in new_tasks if t.id == "EMG-TEST-001")
    assert emg_result.status == TaskStatus.EMERGENCY
    assert emg_result.scheduled_start_minute is not None

    # Zero train conflicts maintained
    assert comparison.optimized.train_conflicts == 0

    # Diff must capture new task and stability
    assert diff.has_changes is True
    assert "EMG-TEST-001" in diff.new_tasks


def test_whatif_outage():
    sections = get_default_sections()
    trains = get_default_trains()
    crews = get_default_crews()
    resources = get_default_resources()
    tasks = get_default_tasks()

    optimizer = RailNexusOptimizer(sections, trains, crews, resources)
    # Simulate track outage on SEC-TDL-ETW from 01:00 to 06:00 (60 to 360 mins)
    outages = [{"section_id": "SEC-TDL-ETW", "start_minute": 60, "end_minute": 360}]
    blocks, updated_tasks, comparison, diff, _ = optimizer.optimize(
        tasks=tasks,
        unavailable_windows=outages,
    )

    # Ensure no block is scheduled on SEC-TDL-ETW during 60-360
    for b in blocks:
        if b.section_id == "SEC-TDL-ETW":
            assert not (b.end_minute > 60 and b.start_minute < 360), f"Block {b.block_id} scheduled during outage window!"


def test_ml_risk_model_and_fallback():
    from ml_risk_model import get_ml_risk_score, reset_ml_model_cache
    import ml_risk_model

    tasks = get_default_tasks()
    t = tasks[0]

    # Test ML score computation
    risk_score, factors = get_ml_risk_score(t)
    assert 1.0 <= risk_score <= 10.0
    assert len(factors) > 0
    assert "factor" in factors[0]
    assert "contribution" in factors[0]
    assert "plain_language" in factors[0]

    # Test graceful fallback when model is marked unavailable
    ml_risk_model._MODEL_AVAILABLE = False
    fb_score, fb_factors = get_ml_risk_score(t)
    assert fb_score == 0.0
    assert fb_factors == []

    # Reset cache back to normal
    reset_ml_model_cache()


def test_priority_engine_ml_blending():
    tasks = get_default_tasks()
    t = tasks[0]
    weights = PriorityWeights(criticality=0.45, urgency=0.35, asset_impact=0.20)
    score, category, breakdown, rationale = calculate_priority_score(t, weights)

    assert 1.0 <= score <= 10.0
    assert "criticality_points" in breakdown
    assert "urgency_points" in breakdown
    assert "asset_impact_points" in breakdown
    # Breakdown must contain ML risk points if scikit-learn is active
    if "ml_risk_points" in breakdown:
        assert breakdown["ml_risk_points"] >= 0.0
        assert "Historical pattern analysis" in rationale or "Evaluated at" in rationale


def test_sqlite_audit_logging():
    from audit_log import log_audit_event, get_recent_audit_logs

    row_id = log_audit_event(
        endpoint="/api/test",
        input_summary="Pytest automated audit test run",
        conflicts=0,
        delay_minutes=0,
        block_hours=4.5,
        efficiency_gain=82.0,
        metadata={"suite": "backend_unit_test"},
    )
    assert row_id is not None
    assert row_id > 0

    logs = get_recent_audit_logs(limit=10)
    assert len(logs) > 0
    latest = logs[0]
    assert latest["endpoint"] == "/api/test"
    assert latest["block_hours"] == 4.5
    assert latest["efficiency_gain"] == 82.0


def test_aws_export_silent_fallback(monkeypatch):
    from cloud_export import export_audit_logs_to_s3

    # Ensure AWS env vars are absent
    monkeypatch.delenv("AWS_ACCESS_KEY_ID", raising=False)
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY", raising=False)
    monkeypatch.delenv("AWS_S3_BUCKET_NAME", raising=False)

    res = export_audit_logs_to_s3()
    assert res["status"] == "skipped"
    assert "AWS export skipped (no credentials)" in res["reason"]


# =============================================================================
# 10 AUTOMATIC PRIORITY ASSESSMENT VALIDATION TESTS
# =============================================================================

def test_higher_defect_severity_yields_higher_criticality():
    """Test 1: Higher defect severity -> higher criticality score."""
    from priority_engine import calculate_criticality
    from synthetic_data import get_default_assets, get_default_sections

    asset = get_default_assets()[0]
    section = get_default_sections()[0]

    task_low = MaintenanceTask(
        id="TEST-T1-LOW",
        title="Low Defect Track Repair",
        department=Department.ENGINEERING,
        section_id=section.id,
        duration_hours=2.0,
        defect_severity=2.0,
        asset_id=asset.asset_id,
    )
    task_high = MaintenanceTask(
        id="TEST-T1-HIGH",
        title="Severe Defect Track Fracture",
        department=Department.ENGINEERING,
        section_id=section.id,
        duration_hours=2.0,
        defect_severity=9.5,
        asset_id=asset.asset_id,
    )

    crit_low = calculate_criticality(task_low, asset, section)
    crit_high = calculate_criticality(task_high, asset, section)

    assert crit_high > crit_low, f"Expected higher criticality for severe defect: {crit_high} vs {crit_low}"


def test_more_overdue_days_yields_higher_urgency():
    """Test 2: More overdue days -> higher urgency score."""
    from priority_engine import calculate_urgency
    from synthetic_data import get_default_assets

    asset = get_default_assets()[0]

    task_fresh = MaintenanceTask(
        id="TEST-T2-FRESH",
        title="On-Schedule Task",
        department=Department.TRACTION,
        section_id="SEC-NDLS-GZB",
        duration_hours=2.0,
        days_overdue=0,
        asset_id=asset.asset_id,
    )
    task_overdue = MaintenanceTask(
        id="TEST-T2-OVERDUE",
        title="Severely Overdue Task",
        department=Department.TRACTION,
        section_id="SEC-NDLS-GZB",
        duration_hours=2.0,
        days_overdue=45,
        asset_id=asset.asset_id,
    )

    urg_fresh = calculate_urgency(task_fresh, asset)
    urg_overdue = calculate_urgency(task_overdue, asset)

    assert urg_overdue > urg_fresh, f"Expected higher urgency for overdue task: {urg_overdue} vs {urg_fresh}"


def test_worse_asset_condition_yields_higher_asset_impact():
    """Test 3: Worse asset condition -> higher asset impact / risk score."""
    from priority_engine import calculate_asset_impact
    from models import Asset
    from synthetic_data import get_default_sections

    section = get_default_sections()[0]
    task = MaintenanceTask(
        id="TEST-T3",
        title="Turnout Blade Inspection",
        department=Department.ENGINEERING,
        section_id=section.id,
        duration_hours=2.0,
    )

    asset_healthy = Asset(
        asset_id="AST-HEALTHY",
        name="Healthy Track",
        asset_type="RAIL_TRACK",
        section_id=section.id,
        condition_score=95.0,
        criticality_factor=8.0,
    )
    asset_degraded = Asset(
        asset_id="AST-DEGRADED",
        name="Degraded Track",
        asset_type="RAIL_TRACK",
        section_id=section.id,
        condition_score=20.0,
        criticality_factor=8.0,
    )

    impact_healthy = calculate_asset_impact(task, asset_healthy, section)
    impact_degraded = calculate_asset_impact(task, asset_degraded, section)

    assert impact_degraded > impact_healthy, f"Expected higher impact on degraded asset: {impact_degraded} vs {impact_healthy}"


def test_higher_traffic_density_yields_higher_asset_impact():
    """Test 4: Higher traffic density corridor -> higher asset impact score."""
    from priority_engine import calculate_asset_impact
    from models import CorridorSection, Asset

    sec_low = CorridorSection(
        id="SEC-LOW",
        code="SEC-LOW",
        name="Low Traffic Branch",
        from_station="STA-A",
        to_station="STA-B",
        distance_km=30.0,
        length_km=30.0,
        max_speed_kmh=80,
        traffic_density=0.35,
        section_criticality=5.0,
    )
    sec_high = CorridorSection(
        id="SEC-HIGH",
        code="SEC-HIGH",
        name="High Traffic Trunk",
        from_station="STA-C",
        to_station="STA-D",
        distance_km=30.0,
        length_km=30.0,
        max_speed_kmh=130,
        traffic_density=0.95,
        section_criticality=5.0,
    )
    asset = Asset(
        asset_id="AST-GENERIC",
        name="Track Section",
        asset_type="RAIL_TRACK",
        section_id="SEC-LOW",
        condition_score=70.0,
        criticality_factor=7.0,
    )
    task = MaintenanceTask(
        id="TEST-T4",
        title="Ballast Cleaning",
        department=Department.ENGINEERING,
        section_id="SEC-LOW",
        duration_hours=2.0,
    )

    impact_low = calculate_asset_impact(task, asset, sec_low)
    impact_high = calculate_asset_impact(task, asset, sec_high)

    assert impact_high > impact_low, f"Expected higher impact on high-density corridor: {impact_high} vs {impact_low}"


def test_emergency_task_gets_maximum_criticality_urgency_and_rank_one():
    """Test 5: Emergency task gets Criticality 10, Urgency 10, Priority 10, and Rank 1."""
    from priority_engine import assess_task_priority, rank_tasks_by_priority

    emg = MaintenanceTask(
        id="TEST-EMG-MANDATORY",
        title="Emergency Track Washout Repair",
        department=Department.ENGINEERING,
        section_id="SEC-NDLS-GZB",
        duration_hours=2.0,
        emergency=True,
        is_emergency=True,
    )
    routine1 = MaintenanceTask(
        id="TEST-ROUTINE-A",
        title="Routine Gauge Check",
        department=Department.ENGINEERING,
        section_id="SEC-NDLS-GZB",
        duration_hours=1.5,
        defect_severity=4.0,
        days_overdue=5,
    )
    routine2 = MaintenanceTask(
        id="TEST-ROUTINE-B",
        title="Signal Lamp Cleaning",
        department=Department.SIGNALLING,
        section_id="SEC-NDLS-GZB",
        duration_hours=1.0,
        defect_severity=3.0,
        days_overdue=2,
    )

    assessed = assess_task_priority(emg)
    assert assessed["criticality"] == 10.0
    assert assessed["urgency"] == 10.0
    assert assessed["final_priority"] == 10.0
    assert assessed["priority_level"] == "CRITICAL"

    ranked = rank_tasks_by_priority([routine1, emg, routine2])
    assert ranked[0].id == "TEST-EMG-MANDATORY"
    assert ranked[0].priority_rank == 1
    assert ranked[0].final_priority == 10.0


def test_healthy_routine_task_gets_lower_priority():
    """Test 6: Healthy routine task receives lower priority score and non-critical tier."""
    from priority_engine import assess_task_priority
    from models import Asset

    healthy_asset = Asset(
        asset_id="AST-PERFECT",
        name="Brand New LED Aspect",
        asset_type="SIGNAL",
        section_id="SEC-ETW-CNB",
        condition_score=98.0,
        failure_count_last_12m=0,
        criticality_factor=5.0,
    )
    routine_task = MaintenanceTask(
        id="TEST-ROUTINE-SAFE",
        title="Routine Periodic Check of Brand New Signal",
        department=Department.SIGNALLING,
        section_id="SEC-ETW-CNB",
        duration_hours=1.0,
        asset_id="AST-PERFECT",
        defect_severity=1.0,
        days_overdue=0,
        inspection_due=False,
    )
    assessed = assess_task_priority(routine_task, asset=healthy_asset)
    assert assessed["final_priority"] < 6.0
    assert assessed["priority_level"] in ("LOW", "MEDIUM")


def test_priority_ranking_sorts_strictly_descending():
    """Test 7: Priority ranking sorts all tasks strictly descending by priority score."""
    from priority_engine import rank_tasks_by_priority
    tasks = get_default_tasks()
    ranked = rank_tasks_by_priority(tasks)

    assert len(ranked) >= 20
    for i in range(len(ranked) - 1):
        curr = ranked[i]
        nxt = ranked[i + 1]
        assert (curr.final_priority >= nxt.final_priority) or curr.is_emergency
        assert curr.priority_rank == i + 1


def test_synthetic_dataset_is_reproducible_with_same_seed():
    """Test 8: Synthetic dataset generation is fully deterministic and reproducible."""
    tasks_run1 = get_default_tasks()
    tasks_run2 = get_default_tasks()

    assert len(tasks_run1) == len(tasks_run2)
    for t1, t2 in zip(tasks_run1, tasks_run2):
        assert t1.id == t2.id
        assert t1.section_id == t2.section_id
        assert t1.final_priority == t2.final_priority
        assert t1.priority_rank == t2.priority_rank


def test_all_priority_scores_remain_within_one_to_ten_bounds():
    """Test 9: All assessed priority metrics strictly conform to [1.0, 10.0] scale."""
    tasks = get_default_tasks()
    for t in tasks:
        assert 1.0 <= t.criticality <= 10.0, f"Criticality out of bounds: {t.criticality} on {t.id}"
        assert 1.0 <= t.urgency <= 10.0, f"Urgency out of bounds: {t.urgency} on {t.id}"
        assert 1.0 <= t.asset_impact <= 10.0, f"Asset impact out of bounds: {t.asset_impact} on {t.id}"
        assert 1.0 <= t.final_priority <= 10.0, f"Final priority out of bounds: {t.final_priority} on {t.id}"
        if t.ml_risk_score is not None:
            assert 1.0 <= t.ml_risk_score <= 10.0, f"ML Risk out of bounds: {t.ml_risk_score} on {t.id}"
        assert t.priority_level in ("CRITICAL", "HIGH", "MEDIUM", "LOW")


def test_department_input_requires_no_manual_priority_factors():
    """Test 10: Department submits only operational requirement; engine computes all factors."""
    from priority_engine import assess_task_priority
    from synthetic_data import get_default_assets, get_default_sections, get_default_crews

    raw_dept_task = MaintenanceTask(
        id="DEPT-SUBMIT-001",
        title="Ultrasonic Rail Flaw Detection Testing",
        department=Department.ENGINEERING,
        section_id="SEC-GZB-ALJN",
        duration_hours=2.0,
        asset_id="AST-TRK-02",
        maintenance_type="RAIL_WELD_REPAIR",
        defect_severity=8.0,
        days_overdue=14,
        inspection_due=True,
        asset_condition=50.0,
    )

    assets_map = {a.asset_id: a for a in get_default_assets()}
    sections_map = {s.id: s for s in get_default_sections()}
    crews = get_default_crews()

    assessed = assess_task_priority(
        raw_dept_task,
        asset=assets_map.get(raw_dept_task.asset_id),
        section=sections_map.get(raw_dept_task.section_id),
        crews=crews,
    )

    assert assessed["criticality"] is not None and assessed["criticality"] > 5.0
    assert assessed["urgency"] is not None and assessed["urgency"] > 5.0
    assert assessed["asset_impact"] is not None and assessed["asset_impact"] > 5.0
    assert assessed["final_priority"] is not None and assessed["final_priority"] > 5.0
    assert assessed["priority_level"] in ("CRITICAL", "HIGH", "MEDIUM", "LOW")
    assert assessed["recommended_crew"] is not None
    assert "priority" in assessed["explanation"] or "Historical pattern analysis" in assessed["explanation"]


def _make_mock_request(headers=None):
    from starlette.requests import Request
    raw_headers = [
        (k.lower().encode("latin-1"), v.encode("latin-1"))
        for k, v in (headers or {}).items()
    ]
    return Request({"type": "http", "method": "POST", "path": "/", "headers": raw_headers})


def test_sqlite_scenario_state_persistence():
    """Test 11: Scenario tasks and constraints persist across saves and clear cleanly."""
    from audit_log import save_scenario_state, load_scenario_state, clear_scenario_state

    clear_scenario_state()
    sample = {
        "tasks": [],
        "unavailable_windows": [{"section_id": "SEC-NDLS-GZB", "start_minute": 60, "end_minute": 120}],
        "disabled_crews": ["CREW-ENG-02"],
        "disabled_resources": [],
        "weights": {"criticality": 0.45, "urgency": 0.35, "asset_impact": 0.20},
    }
    assert save_scenario_state(sample) is True
    loaded = load_scenario_state()
    assert loaded is not None
    assert loaded["disabled_crews"] == ["CREW-ENG-02"]
    assert len(loaded["unavailable_windows"]) == 1
    assert clear_scenario_state() is True
    assert load_scenario_state() is None


def test_role_auth_login_and_rbac_enforcement():
    """Test 12: Role tokens enforce COA vs TMS/SMMS/TDMS permissions cleanly."""
    from fastapi import HTTPException
    import app as backend_app

    tms_session = backend_app.login_role(
        backend_app.LoginRequest(role="TMS", user_name="Vikram Singh", designation="Sr. DEE")
    )
    coa_session = backend_app.login_role(
        backend_app.LoginRequest(role="COA", user_name="Rajesh Sharma", designation="Chief Controller")
    )

    tms_req = _make_mock_request({"X-Rail-Role-Token": tms_session["token"]})
    coa_req = _make_mock_request({"X-Rail-Role-Token": coa_session["token"]})
    bad_req = _make_mock_request({"X-Rail-Role-Token": "invalid-token-xyz"})

    # Invalid token -> 401
    with pytest.raises(HTTPException) as exc_401:
        backend_app.require_role(bad_req, ["COA"])
    assert exc_401.value.status_code == 401

    # TMS hitting COA-only endpoint -> 403
    with pytest.raises(HTTPException) as exc_403:
        backend_app.require_role(tms_req, ["COA"])
    assert exc_403.value.status_code == 403

    # TMS submitting for Engineering -> 403
    with pytest.raises(HTTPException) as exc_dept:
        backend_app.require_role(tms_req, ["COA", "TMS"], target_department=Department.ENGINEERING)
    assert exc_dept.value.status_code == 403

    # TMS submitting for Traction -> allowed
    allowed_tms = backend_app.require_role(tms_req, ["COA", "TMS"], target_department=Department.TRACTION)
    assert allowed_tms["role"] == "TMS"

    # COA accessing COA-only endpoint -> allowed
    allowed_coa = backend_app.require_role(coa_req, ["COA"])
    assert allowed_coa["role"] == "COA"


def test_api_submit_auto_priority_and_live_status():
    """Test 13: Submitting task via API without manual priority fields computes full assessment & persists."""
    import app as backend_app
    from audit_log import clear_scenario_state

    coa_session = backend_app.login_role(
        backend_app.LoginRequest(role="COA", user_name="Rajesh Sharma")
    )
    coa_req = _make_mock_request({"X-Rail-Role-Token": coa_session["token"]})

    backend_app.reset_scenario(coa_req)
    initial_count = len(backend_app.state.tasks)

    tms_session = backend_app.login_role(
        backend_app.LoginRequest(role="TMS", user_name="Vikram Singh")
    )
    tms_req = _make_mock_request({"X-Rail-Role-Token": tms_session["token"]})

    sub = backend_app.submit_task(
        backend_app.SubmitTaskRequest(
            title="Auto-Assessed 25kV Cat-Wire Tension Check",
            department=Department.TRACTION,
            section_id="SEC-ALJN-TDL",
            asset_id="AST-OHE-06",
            maintenance_type="OHE_WIRE_REPAIR",
            duration_hours=2.0,
            defect_severity=8.5,
            days_overdue=25,
            inspection_due=True,
            power_block_required=True,
        ),
        tms_req,
    )

    assert sub["success"] is True
    assert sub["total_queued"] == initial_count + 1
    assert sub["assessment"]["final_priority"] > 6.5
    assert sub["assessment"]["priority_level"] in ("CRITICAL", "HIGH")
    assert sub["task"]["priority_rank"] is not None

    live = backend_app.get_live_status()
    assert live["total_tasks"] == initial_count + 1
    assert "active_trains_now" in live
    assert len(live["assets"]) == 13

    # Clean up test state back to defaults
    backend_app.reset_scenario(coa_req)
    clear_scenario_state()


def test_joint_opportunity_accept_endpoint():
    """Test 14: Joint opportunity acceptance endpoint records bundling preference cleanly."""
    import app as backend_app
    from audit_log import clear_scenario_state

    coa_session = backend_app.login_role(
        backend_app.LoginRequest(role="COA", user_name="Rajesh Sharma")
    )
    coa_req = _make_mock_request({"X-Rail-Role-Token": coa_session["token"]})
    backend_app.reset_scenario(coa_req)

    opps = backend_app.get_joint_opportunities()
    assert opps["count"] > 0
    first_id = opps["opportunities"][0]["id"]

    res = backend_app.accept_joint_opportunity({"id": first_id}, coa_req)
    assert res["success"] is True
    assert res["id"] == first_id

    backend_app.reset_scenario(coa_req)
    clear_scenario_state()


def test_infeasible_emergency_never_drops_existing_tasks():
    """Test 15: Even if an emergency has impossible duration for section gaps, solver never clears tasks."""
    sections = get_default_sections()
    trains = get_default_trains()
    crews = get_default_crews()
    resources = get_default_resources()
    tasks = get_default_tasks()

    # 4.0h emergency on SEC-ALJN-TDL (max train gap is ~2.4h)
    impossible_emg = MaintenanceTask(
        id="EMG-IMPOSSIBLE-TEST",
        title="EMERGENCY: 4h Full Section Overhaul",
        department=Department.ENGINEERING,
        section_id="SEC-ALJN-TDL",
        duration_hours=4.0,
        criticality=10.0,
        urgency=10.0,
        asset_impact=10.0,
        crew_id="CREW-ENG-01",
        traffic_block_required=True,
        is_emergency=True,
        status=TaskStatus.EMERGENCY,
    )

    optimizer = RailNexusOptimizer(sections, trains, crews, resources)
    blocks, updated_tasks, comparison, diff, metadata = optimizer.optimize([impossible_emg] + tasks)

    assert len(updated_tasks) == len(tasks) + 1
    assert len(blocks) > 0
    assert metadata["solver_status"] in ("OPTIMAL", "FEASIBLE")


if __name__ == "__main__":
    pytest.main(["-v", __file__])
