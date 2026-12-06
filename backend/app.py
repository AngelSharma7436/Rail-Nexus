"""
Rail Nexus - FastAPI Application Server
Decision-Support API for Indian Railways Maintenance Block Planning.
Houses the OR-Tools CP-SAT engine, explainability generator, dynamic re-optimizer,
and serves the futuristic railway control-room dashboard.
"""

import os
import secrets
from datetime import datetime
from typing import List, Dict, Any, Optional
from fastapi import FastAPI, HTTPException, BackgroundTasks, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from audit_log import (
    log_audit_event,
    get_recent_audit_logs,
    save_scenario_state,
    load_scenario_state,
    clear_scenario_state,
)
from cloud_export import export_audit_logs_to_s3

from models import (
    Department,
    TrainCategory,
    CorridorSection,
    Train,
    Crew,
    Resource,
    MaintenanceTask,
    ScheduledBlock,
    PriorityWeights,
    BenchmarkMetrics,
    ComparisonResult,
    ScheduleDiff,
    OptimizationResponse,
    TaskStatus,
    Asset,
)
from synthetic_data import (
    get_default_sections,
    get_default_assets,
    get_default_trains,
    get_default_crews,
    get_default_resources,
    get_default_tasks,
)
from optimizer import RailNexusOptimizer
from explainability import generate_task_explanations
from baseline_scheduler import run_baseline_schedule
from priority_engine import assess_task_priority, rank_tasks_by_priority


# In-memory session state backed by SQLite scenario persistence
class SessionState:
    def __init__(self):
        self.reset(clear_db=False)
        self._load_from_db()

    def reset(self, clear_db: bool = True):
        self.sections: List[CorridorSection] = get_default_sections()
        self.assets: List[Asset] = get_default_assets()
        self.trains: List[Train] = get_default_trains()
        self.crews: List[Crew] = get_default_crews()
        self.resources: List[Resource] = get_default_resources()
        self.tasks: List[MaintenanceTask] = get_default_tasks()
        self.weights: PriorityWeights = PriorityWeights()
        self.scheduled_blocks: List[ScheduledBlock] = []
        self.previous_blocks: Optional[List[ScheduledBlock]] = None
        self.last_diff: Optional[ScheduleDiff] = None
        self.unavailable_windows: List[Dict[str, Any]] = []
        self.disabled_crews: List[str] = []
        self.disabled_resources: List[str] = []
        self.safety_buffer_minutes: int = 20
        self.last_optimization_response: Optional[OptimizationResponse] = None
        if clear_db:
            clear_scenario_state()

    def persist(self):
        """Saves mutable scenario state (tasks, outages, disabled resources, weights) to SQLite."""
        if not self.tasks:
            return
        payload = {
            "tasks": [t.model_dump(mode="json") for t in self.tasks],
            "unavailable_windows": self.unavailable_windows,
            "disabled_crews": self.disabled_crews,
            "disabled_resources": self.disabled_resources,
            "weights": self.weights.model_dump(mode="json"),
        }
        save_scenario_state(payload)

    def _load_from_db(self):
        """Restores previously persisted scenario tasks & constraints on server boot."""
        saved = load_scenario_state()
        if not saved:
            return
        try:
            saved_tasks = saved.get("tasks") or []
            if len(saved_tasks) > 0:
                self.tasks = [MaintenanceTask(**t) for t in saved_tasks]
            if "unavailable_windows" in saved:
                self.unavailable_windows = saved["unavailable_windows"]
            if "disabled_crews" in saved:
                self.disabled_crews = saved["disabled_crews"]
            if "disabled_resources" in saved:
                self.disabled_resources = saved["disabled_resources"]
            if saved.get("weights"):
                self.weights = PriorityWeights(**saved["weights"])
        except Exception:
            # Fall back safely to default synthetic data if schema differs
            pass


state = SessionState()
app = FastAPI(title="Rail Nexus API", version="2.1.0")

# Lightweight Role-Based Session Store (COA, TMS, SMMS, TDMS)
SESSION_TOKENS: Dict[str, Dict[str, Any]] = {}

ROLE_DEPT_MAP: Dict[str, Optional[Department]] = {
    "COA": None,  # Control Room has access to all departments
    "TMS": Department.TRACTION,
    "SMMS": Department.SIGNALLING,
    "TDMS": Department.ENGINEERING,
}


class LoginRequest(BaseModel):
    role: str
    user_name: str
    designation: Optional[str] = None


def _get_session_from_request(request: Request) -> Optional[Dict[str, Any]]:
    token = request.headers.get("X-Rail-Role-Token")
    if not token:
        return None
    session = SESSION_TOKENS.get(token)
    if not session:
        raise HTTPException(status_code=401, detail="Invalid or expired role session token. Please re-select your role.")
    return session


def require_role(request: Request, allowed_roles: List[str], target_department: Optional[Department] = None) -> Optional[Dict[str, Any]]:
    """
    Enforces role-based authorization when an active session token is supplied.
    Preserves unauthenticated local script/healthcheck access when no token header is present.
    """
    session = _get_session_from_request(request)
    if session is None:
        return None

    role = session["role"]
    if role not in allowed_roles:
        raise HTTPException(
            status_code=403,
            detail=f"Access denied for role '{role}'. Required authority: {', '.join(allowed_roles)}.",
        )

    if target_department is not None and role != "COA":
        expected_dept = ROLE_DEPT_MAP.get(role)
        if expected_dept and target_department != expected_dept:
            raise HTTPException(
                status_code=403,
                detail=f"Role '{role}' can only submit requests for {expected_dept.value}.",
            )
    return session


@app.post("/api/auth/login")
def login_role(req: LoginRequest):
    """Issues a scoped session token for COA, TMS, SMMS, or TDMS workspace."""
    role = req.role.upper().strip()
    if role not in ROLE_DEPT_MAP:
        raise HTTPException(status_code=400, detail=f"Unsupported role '{req.role}'. Must be COA, TMS, SMMS, or TDMS.")

    token = secrets.token_urlsafe(24)
    dept = ROLE_DEPT_MAP[role]
    permissions = (
        ["optimize", "whatif", "reset", "approve", "emergency", "view_all"]
        if role == "COA"
        else ["submit_task", "emergency", "view_own_department"]
    )
    session_data = {
        "token": token,
        "role": role,
        "user_name": req.user_name,
        "designation": req.designation or role,
        "department": dept.value if dept else "Central Operations Authority",
        "permissions": permissions,
        "issued_at": datetime.now().isoformat(),
    }
    SESSION_TOKENS[token] = session_data
    return {"success": True, **session_data}


@app.get("/api/auth/session")
def get_auth_session(request: Request):
    """Returns details for the active X-Rail-Role-Token session."""
    session = _get_session_from_request(request)
    if not session:
        return {"authenticated": False, "mode": "anonymous_local"}
    return {"authenticated": True, **session}

# CORS middleware for open accessibility
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# -----------------------------------------------------------------------------
# Request Payloads
# -----------------------------------------------------------------------------
class EmergencyRequest(BaseModel):
    title: str = Field(..., example="Emergency Rail Fracture Detected on Up-Line")
    department: Department = Field(..., example=Department.ENGINEERING)
    section_id: str = Field(..., example="SEC-GZB-ALJN")
    duration_hours: float = Field(2.0, ge=0.5, le=6.0)
    criticality: float = Field(10.0, ge=1.0, le=10.0)
    urgency: float = Field(10.0, ge=1.0, le=10.0)
    asset_impact: float = Field(9.5, ge=1.0, le=10.0)
    crew_id: Optional[str] = None
    resource_id: Optional[str] = None
    notes: Optional[str] = "Critical flaw identified by track patrolman. Immediate speed restriction required until block granted."


class WhatIfRequest(BaseModel):
    unavailable_section_id: Optional[str] = None
    outage_start_minute: Optional[int] = None
    outage_end_minute: Optional[int] = None
    disabled_crew_ids: Optional[List[str]] = None
    disabled_resource_ids: Optional[List[str]] = None
    weights: Optional[PriorityWeights] = None
    clear_outages: bool = False


# -----------------------------------------------------------------------------
# API Endpoints
# -----------------------------------------------------------------------------
@app.get("/api/scenario")
def get_scenario():
    """Returns current scenario entities and configuration."""
    return {
        "corridor": "Northern / North Central Railway (Delhi - Ghaziabad - Kanpur Trunk Corridor)",
        "sections": [s.model_dump() for s in state.sections],
        "assets": [a.model_dump() for a in state.assets],
        "trains": [t.model_dump() for t in state.trains],
        "crews": [c.model_dump() for c in state.crews],
        "resources": [r.model_dump() for r in state.resources],
        "tasks": [t.model_dump() for t in state.tasks],
        "weights": state.weights.model_dump(),
        "unavailable_windows": state.unavailable_windows,
        "disabled_crews": state.disabled_crews,
        "safety_buffer_minutes": state.safety_buffer_minutes,
    }


@app.post("/api/optimize", response_model=OptimizationResponse)
def optimize_schedule(
    request: Request,
    weights: Optional[PriorityWeights] = None,
    background_tasks: BackgroundTasks = BackgroundTasks(),
):
    """Runs Google OR-Tools CP-SAT optimizer and returns full decision support payload."""
    require_role(request, ["COA"])
    if weights:
        state.weights = weights

    optimizer = RailNexusOptimizer(
        sections=state.sections,
        trains=state.trains,
        crews=state.crews,
        resources=state.resources,
        safety_buffer_minutes=state.safety_buffer_minutes,
    )

    blocks, updated_tasks, comparison, diff, metadata = optimizer.optimize(
        tasks=state.tasks,
        weights=state.weights,
        previous_schedule=state.previous_blocks,
        unavailable_windows=state.unavailable_windows,
        disabled_crew_ids=state.disabled_crews,
        disabled_resource_ids=state.disabled_resources,
    )

    state.scheduled_blocks = blocks
    state.previous_blocks = [b.model_copy() for b in blocks]
    state.tasks = updated_tasks
    state.last_diff = diff

    crew_map = {c.id: c for c in state.crews}
    res_map = {r.id: r for r in state.resources}

    explanations = generate_task_explanations(
        tasks=updated_tasks,
        blocks=blocks,
        trains=state.trains,
        crews=crew_map,
        resources=res_map,
        weights=state.weights,
        safety_buffer_minutes=state.safety_buffer_minutes,
    )

    response = OptimizationResponse(
        success=True,
        timestamp=datetime.now().isoformat(),
        status_message=f"CP-SAT solver converged with status: {metadata.get('solver_status', 'FEASIBLE')} in {metadata.get('solve_time_seconds')}s",
        blocks=blocks,
        tasks=updated_tasks,
        explanations=explanations,
        benchmark=comparison,
        diff=diff,
        scenario_metadata={
            **metadata,
            "corridor": "NDLS - GZB - CNB",
            "active_outages": len(state.unavailable_windows),
            "disabled_crews": len(state.disabled_crews),
        },
    )

    state.last_optimization_response = response
    state.persist()

    # Asynchronous audit log persistence & optional cloud sync (0ms blocking overhead)
    background_tasks.add_task(
        log_audit_event,
        endpoint="/api/optimize",
        input_summary=f"CP-SAT optimization run across {len(updated_tasks)} maintenance tasks",
        conflicts=comparison.optimized.train_conflicts,
        delay_minutes=comparison.optimized.estimated_passenger_delay_minutes,
        block_hours=comparison.optimized.total_block_hours,
        efficiency_gain=comparison.efficiency_gain_percent,
        metadata={
            "solver_status": metadata.get("solver_status"),
            "solve_time_seconds": metadata.get("solve_time_seconds"),
            "blocks_created": len(blocks),
        },
    )
    background_tasks.add_task(export_audit_logs_to_s3)

    return response


@app.post("/api/emergency", response_model=OptimizationResponse)
def add_emergency_task(
    emergency: EmergencyRequest,
    request: Request,
    background_tasks: BackgroundTasks = BackgroundTasks(),
):
    """
    Dynamically injects an emergency maintenance task into the schedule
    and triggers adaptive re-optimization with shift-minimization.
    """
    require_role(request, ["COA", "TMS", "SMMS", "TDMS"], target_department=emergency.department)
    # Pick a suitable crew if not supplied
    crew_id = emergency.crew_id
    if not crew_id:
        dept_crews = [c.id for c in state.crews if c.department == emergency.department and c.id not in state.disabled_crews]
        crew_id = dept_crews[0] if dept_crews else state.crews[0].id

    task_id = f"EMG-{emergency.department.value[:3].upper()}-{len(state.tasks) + 1:03d}"
    new_task = MaintenanceTask(
        id=task_id,
        title=f"EMERGENCY: {emergency.title}",
        department=emergency.department,
        section_id=emergency.section_id,
        duration_hours=emergency.duration_hours,
        criticality=emergency.criticality,
        urgency=emergency.urgency,
        asset_impact=emergency.asset_impact,
        crew_id=crew_id,
        resource_id=emergency.resource_id,
        power_block_required=(emergency.department == Department.TRACTION),
        traffic_block_required=True,
        joint_compatible_with=[Department.SIGNALLING] if emergency.department == Department.ENGINEERING else [],
        is_emergency=True,
        status=TaskStatus.EMERGENCY,
        notes=emergency.notes,
    )

    # Prepend emergency task to priority queue
    state.tasks.insert(0, new_task)

    # Optimize with dynamic stability against previous schedule
    optimizer = RailNexusOptimizer(
        sections=state.sections,
        trains=state.trains,
        crews=state.crews,
        resources=state.resources,
        safety_buffer_minutes=state.safety_buffer_minutes,
    )

    blocks, updated_tasks, comparison, diff, metadata = optimizer.optimize(
        tasks=state.tasks,
        weights=state.weights,
        previous_schedule=state.previous_blocks,
        unavailable_windows=state.unavailable_windows,
        disabled_crew_ids=state.disabled_crews,
        disabled_resource_ids=state.disabled_resources,
        emergency_reason=f"Emergency Event: {new_task.title} on {new_task.section_id}",
    )

    state.scheduled_blocks = blocks
    state.previous_blocks = [b.model_copy() for b in blocks]
    state.tasks = updated_tasks
    state.last_diff = diff

    crew_map = {c.id: c for c in state.crews}
    res_map = {r.id: r for r in state.resources}

    explanations = generate_task_explanations(
        tasks=updated_tasks,
        blocks=blocks,
        trains=state.trains,
        crews=crew_map,
        resources=res_map,
        weights=state.weights,
        safety_buffer_minutes=state.safety_buffer_minutes,
    )

    response = OptimizationResponse(
        success=True,
        timestamp=datetime.now().isoformat(),
        status_message=f"Emergency task {task_id} successfully accommodated. Schedule re-optimized in {metadata.get('solve_time_seconds')}s.",
        blocks=blocks,
        tasks=updated_tasks,
        explanations=explanations,
        benchmark=comparison,
        diff=diff,
        scenario_metadata=metadata,
    )

    state.last_optimization_response = response
    state.persist()

    background_tasks.add_task(
        log_audit_event,
        endpoint="/api/emergency",
        input_summary=f"Emergency injection: {new_task.title} on {new_task.section_id}",
        conflicts=comparison.optimized.train_conflicts,
        delay_minutes=comparison.optimized.estimated_passenger_delay_minutes,
        block_hours=comparison.optimized.total_block_hours,
        efficiency_gain=comparison.efficiency_gain_percent,
        metadata={"emergency_task_id": task_id, "section": new_task.section_id},
    )
    background_tasks.add_task(export_audit_logs_to_s3)

    return response


@app.post("/api/whatif", response_model=OptimizationResponse)
def simulate_what_if(
    req: WhatIfRequest,
    request: Request,
    background_tasks: BackgroundTasks = BackgroundTasks(),
):
    """
    Simulates operational constraints (section outage, crew shortage, priority weight shifts)
    and adaptively recalculates the corridor schedule.
    """
    require_role(request, ["COA"])
    if req.clear_outages:
        state.unavailable_windows.clear()
        state.disabled_crews.clear()
        state.disabled_resources.clear()

    if req.unavailable_section_id:
        s_start = req.outage_start_minute if req.outage_start_minute is not None else 60
        s_end = req.outage_end_minute if req.outage_end_minute is not None else 300
        state.unavailable_windows.append({
            "section_id": req.unavailable_section_id,
            "start_minute": s_start,
            "end_minute": s_end,
            "reason": f"Track Outage / Weather / VIP Movement ({s_start//60:02d}:{s_start%60:02d}-{s_end//60:02d}:{s_end%60:02d})",
        })

    if req.disabled_crew_ids:
        state.disabled_crews = list(set(state.disabled_crews + req.disabled_crew_ids))

    if req.disabled_resource_ids:
        state.disabled_resources = list(set(state.disabled_resources + req.disabled_resource_ids))

    if req.weights:
        state.weights = req.weights

    optimizer = RailNexusOptimizer(
        sections=state.sections,
        trains=state.trains,
        crews=state.crews,
        resources=state.resources,
        safety_buffer_minutes=state.safety_buffer_minutes,
    )

    blocks, updated_tasks, comparison, diff, metadata = optimizer.optimize(
        tasks=state.tasks,
        weights=state.weights,
        previous_schedule=state.previous_blocks,
        unavailable_windows=state.unavailable_windows,
        disabled_crew_ids=state.disabled_crews,
        disabled_resource_ids=state.disabled_resources,
        emergency_reason="What-If Simulation Applied",
    )

    state.scheduled_blocks = blocks
    state.previous_blocks = [b.model_copy() for b in blocks]
    state.tasks = updated_tasks
    state.last_diff = diff

    crew_map = {c.id: c for c in state.crews}
    res_map = {r.id: r for r in state.resources}

    explanations = generate_task_explanations(
        tasks=updated_tasks,
        blocks=blocks,
        trains=state.trains,
        crews=crew_map,
        resources=res_map,
        weights=state.weights,
        safety_buffer_minutes=state.safety_buffer_minutes,
    )

    response = OptimizationResponse(
        success=True,
        timestamp=datetime.now().isoformat(),
        status_message="What-If simulation recalculated successfully.",
        blocks=blocks,
        tasks=updated_tasks,
        explanations=explanations,
        benchmark=comparison,
        diff=diff,
        scenario_metadata=metadata,
    )

    state.last_optimization_response = response
    state.persist()

    background_tasks.add_task(
        log_audit_event,
        endpoint="/api/whatif",
        input_summary=f"What-If constraint scenario: section={req.unavailable_section_id}, disabled_crews={req.disabled_crew_ids}",
        conflicts=comparison.optimized.train_conflicts,
        delay_minutes=comparison.optimized.estimated_passenger_delay_minutes,
        block_hours=comparison.optimized.total_block_hours,
        efficiency_gain=comparison.efficiency_gain_percent,
        metadata={"active_outages": len(state.unavailable_windows)},
    )
    background_tasks.add_task(export_audit_logs_to_s3)

    return response


@app.get("/api/audit-log")
def get_audit_trail(limit: int = 20):
    """
    Returns the immutable regulatory decision audit trail from SQLite.
    Demonstrates CRS compliance and production-ready persistence.
    """
    logs = get_recent_audit_logs(limit=limit)
    return {
        "status": "success",
        "total": len(logs),
        "limit": limit,
        "logs": logs,
    }


@app.post("/api/cloud/sync-audit")
def sync_audit_to_cloud(limit: int = 50):
    """
    Triggers optional AWS S3 export of audit records.
    Silently skips if AWS credentials are not configured.
    """
    return export_audit_logs_to_s3(limit=limit)


class SubmitTaskRequest(BaseModel):
    title: str
    department: Department
    section_id: str
    duration_hours: float = 2.0
    maintenance_type: Optional[str] = None
    asset_id: Optional[str] = None
    defect_severity: Optional[float] = 5.0
    days_overdue: Optional[int] = 0
    inspection_due: Optional[bool] = False
    asset_condition: Optional[float] = 80.0
    criticality: Optional[float] = None
    urgency: Optional[float] = None
    asset_impact: Optional[float] = None
    crew_id: Optional[str] = None
    resource_id: Optional[str] = None
    power_block_required: bool = False
    traffic_block_required: bool = True
    notes: Optional[str] = None
    is_emergency: bool = False


@app.post("/api/tasks/submit")
def submit_task(req: SubmitTaskRequest, request: Request):
    """
    Submits a new maintenance block request from TMS, SMMS, or TDMS into COA queue.
    Departments provide raw maintenance requirements.
    Rail Nexus automatically calculates Criticality, Urgency, Asset Impact, ML Risk, and Priority!
    """
    require_role(request, ["COA", "TMS", "SMMS", "TDMS"], target_department=req.department)
    # Assign appropriate department crew if not provided
    crew_id = req.crew_id
    if not crew_id:
        dept_crews = [c.id for c in state.crews if c.department == req.department and c.id not in state.disabled_crews]
        crew_id = dept_crews[0] if dept_crews else state.crews[0].id

    # Generate distinct Task ID
    dept_prefix = "ENG"
    if "Signalling" in req.department.value:
        dept_prefix = "SNT"
    elif "Traction" in req.department.value:
        dept_prefix = "TRX"

    task_id = f"TASK-{dept_prefix}-{len(state.tasks) + 101}"

    # Set joint compatibility
    joint_compat = []
    if req.department == Department.ENGINEERING:
        joint_compat = [Department.SIGNALLING, Department.TRACTION]
    elif req.department == Department.SIGNALLING:
        joint_compat = [Department.ENGINEERING, Department.TRACTION]
    elif req.department == Department.TRACTION:
        joint_compat = [Department.ENGINEERING, Department.SIGNALLING]

    new_task = MaintenanceTask(
        id=task_id,
        title=req.title,
        department=req.department,
        section_id=req.section_id,
        duration_hours=req.duration_hours,
        crew_id=crew_id,
        resource_id=req.resource_id,
        power_block_required=req.power_block_required,
        traffic_block_required=req.traffic_block_required,
        joint_compatible_with=joint_compat,
        status=TaskStatus.EMERGENCY if req.is_emergency else TaskStatus.PENDING,
        is_emergency=req.is_emergency,
        emergency=req.is_emergency,
        notes=req.notes or f"Submitted by {req.department.value} workspace.",
        maintenance_type=req.maintenance_type,
        asset_id=req.asset_id,
        defect_severity=req.defect_severity if req.defect_severity is not None else 5.0,
        days_overdue=req.days_overdue if req.days_overdue is not None else 0,
        inspection_due=bool(req.inspection_due),
        asset_condition=req.asset_condition if req.asset_condition is not None else 80.0,
    )

    # Automatically derive priority factors and plain-language explanation
    asset_obj = next((a for a in state.assets if a.asset_id == req.asset_id), None) if req.asset_id else None
    sec_obj = next((s for s in state.sections if s.id == req.section_id), None)
    assessment = assess_task_priority(new_task, asset=asset_obj, section=sec_obj, crews=state.crews, resources=state.resources)

    # Honor manual overrides only if explicitly provided in legacy mode
    if req.criticality is not None:
        new_task.criticality = req.criticality
    if req.urgency is not None:
        new_task.urgency = req.urgency
    if req.asset_impact is not None:
        new_task.asset_impact = req.asset_impact

    if req.is_emergency:
        state.tasks.insert(0, new_task)
    else:
        state.tasks.append(new_task)

    # Re-compute ranking across queue and persist to SQLite
    assets_map = {a.asset_id: a for a in state.assets}
    sections_map = {s.id: s for s in state.sections}
    crews_map = {c.id: c for c in state.crews}
    resources_map = {r.id: r for r in state.resources}
    rank_tasks_by_priority(
        state.tasks,
        assets_map=assets_map,
        sections_map=sections_map,
        crews_map=crews_map,
        resources_map=resources_map,
    )
    state.persist()

    return {
        "success": True,
        "message": f"Block request {task_id} successfully assessed & queued into COA review.",
        "task": new_task.model_dump(),
        "assessment": assessment,
        "total_queued": len(state.tasks),
    }


@app.get("/api/priority-assessment")
def get_priority_assessment():
    """
    Returns the automated multi-criteria priority ranking of all current maintenance tasks
    with factor breakdowns, ML risk scores, and plain-language explainability.
    """
    assets_map = {a.asset_id: a for a in state.assets}
    sections_map = {s.id: s for s in state.sections}
    crews_map = {c.id: c for c in state.crews}
    resources_map = {r.id: r for r in state.resources}

    ranked = rank_tasks_by_priority(
        state.tasks,
        assets_map=assets_map,
        sections_map=sections_map,
        crews_map=crews_map,
        resources_map=resources_map,
    )
    return {
        "status": "success",
        "total_tasks": len(ranked),
        "assessments": [
            {
                "task_id": t.id,
                "task_title": t.title,
                "department": t.department.value if hasattr(t.department, "value") else str(t.department),
                "section_id": t.section_id,
                "criticality": t.criticality,
                "urgency": t.urgency,
                "asset_impact": t.asset_impact,
                "ml_risk_score": t.ml_risk_score,
                "base_priority": t.base_priority,
                "final_priority": t.final_priority,
                "priority_level": t.priority_level,
                "priority_rank": t.priority_rank,
                "recommended_crew": t.recommended_crew,
                "recommended_resource": t.recommended_resource,
                "explanation": t.priority_explanation,
            }
            for t in ranked
        ],
    }


@app.post("/api/tasks/{task_id}/status")
def update_task_status(task_id: str, status_payload: Dict[str, str], request: Request):
    """COA updates request status (Approve, Reject, Defer)."""
    require_role(request, ["COA"])
    new_status = status_payload.get("status")
    for t in state.tasks:
        if t.id == task_id:
            if new_status == "Approved":
                t.status = TaskStatus.SCHEDULED
            elif new_status == "Rejected":
                t.status = TaskStatus.DEFERRED
            elif new_status == "Pending":
                t.status = TaskStatus.PENDING
            state.persist()
            return {"success": True, "task_id": task_id, "status": t.status}
    raise HTTPException(status_code=404, detail="Task not found")


def _build_joint_opportunities() -> List[Dict[str, Any]]:
    """Computes cross-department co-location opportunities across corridor sections."""
    opportunities = []
    section_tasks: Dict[str, List[MaintenanceTask]] = {}
    for t in state.tasks:
        section_tasks.setdefault(t.section_id, []).append(t)

    pair_id = 1
    for sec_id, t_list in section_tasks.items():
        n = len(t_list)
        for i in range(n):
            for j in range(i + 1, n):
                t1 = t_list[i]
                t2 = t_list[j]
                if t1.department != t2.department and (
                    t2.department in t1.joint_compatible_with or len(t1.joint_compatible_with) == 0
                ):
                    combined_dur = max(t1.duration_hours, t2.duration_hours)
                    separate_dur = t1.duration_hours + t2.duration_hours
                    savings = round(separate_dur - combined_dur, 1)

                    already_joint = False
                    for b in state.scheduled_blocks:
                        if b.is_joint_block and t1.id in b.tasks and t2.id in b.tasks:
                            already_joint = True
                            break

                    sec_obj = next((s for s in state.sections if s.id == sec_id), None)
                    sec_name = sec_obj.name if sec_obj else sec_id

                    opportunities.append({
                        "id": f"JOINT-OPP-{pair_id:03d}",
                        "section_id": sec_id,
                        "section_name": sec_name,
                        "task1": {
                            "id": t1.id,
                            "title": t1.title,
                            "department": t1.department.value,
                            "duration_hours": t1.duration_hours,
                        },
                        "task2": {
                            "id": t2.id,
                            "title": t2.title,
                            "department": t2.department.value,
                            "duration_hours": t2.duration_hours,
                        },
                        "combined_duration_hours": combined_dur,
                        "hours_saved": savings,
                        "status": "Merged" if already_joint else "Opportunity Detected",
                        "is_active": already_joint,
                    })
                    pair_id += 1
    return opportunities


@app.get("/api/joint-opportunities")
def get_joint_opportunities():
    """Finds cross-department tasks on the same section that can be merged into a single block."""
    opportunities = _build_joint_opportunities()
    return {"opportunities": opportunities, "count": len(opportunities)}


@app.post("/api/joint-opportunities/accept")
def accept_joint_opportunity(payload: Dict[str, str], request: Request):
    """Marks a cross-department pair for prioritized joint block bundling in CP-SAT."""
    require_role(request, ["COA"])
    opp_id = payload.get("id")
    opportunities = _build_joint_opportunities()
    match = next((o for o in opportunities if o["id"] == opp_id), None)
    if not match:
        raise HTTPException(status_code=404, detail=f"Joint opportunity '{opp_id}' not found.")

    t1 = next((t for t in state.tasks if t.id == match["task1"]["id"]), None)
    t2 = next((t for t in state.tasks if t.id == match["task2"]["id"]), None)
    if t1 and t2:
        if t2.department not in t1.joint_compatible_with:
            t1.joint_compatible_with.append(t2.department)
        if t1.department not in t2.joint_compatible_with:
            t2.joint_compatible_with.append(t1.department)
        # Align preferred start minute if one has a valid preference
        if t1.preferred_start_minute is not None and t2.preferred_start_minute is None:
            t2.preferred_start_minute = t1.preferred_start_minute
        elif t2.preferred_start_minute is not None and t1.preferred_start_minute is None:
            t1.preferred_start_minute = t2.preferred_start_minute
        state.persist()

    return {"success": True, "id": opp_id, "message": f"Joint merge preference recorded for {opp_id}."}


@app.post("/api/reset")
def reset_scenario(request: Request):
    """Resets the scenario to default state."""
    require_role(request, ["COA"])
    state.reset(clear_db=True)
    return {"success": True, "message": "Corridor scenario reset to default."}


@app.get("/api/live-status")
def get_live_status():
    """
    Lightweight telemetry & live queue sync endpoint for dashboard auto-polling.
    Reports active corridor train movements at the current IST minute of day,
    queued task counts, and latest schedule snapshot without re-running CP-SAT.
    """
    now = datetime.now()
    current_minute = now.hour * 60 + now.minute
    active_trains = []
    for tr in state.trains:
        for transit in tr.transits:
            if transit.entry_minute <= current_minute <= transit.exit_minute:
                active_trains.append({
                    "train_number": tr.train_number,
                    "name": tr.name,
                    "category": tr.category.value if hasattr(tr.category, "value") else str(tr.category),
                    "section_id": transit.section_id,
                    "window": f"{transit.entry_minute // 60:02d}:{transit.entry_minute % 60:02d}-{transit.exit_minute // 60:02d}:{transit.exit_minute % 60:02d}",
                })
                break

    pending_count = sum(1 for t in state.tasks if t.status == TaskStatus.PENDING)
    emergency_count = sum(1 for t in state.tasks if t.is_emergency)
    critical_assets = sum(1 for a in state.assets if a.health_status.value in ("CRITICAL", "DEGRADED"))

    return {
        "timestamp": now.isoformat(),
        "ist_minute": current_minute,
        "telemetry_mode": "SIMULATED_CORRIDOR_FEED",
        "total_tasks": len(state.tasks),
        "pending_tasks": pending_count,
        "emergency_tasks": emergency_count,
        "degraded_or_critical_assets": critical_assets,
        "active_trains_now": active_trains,
        "active_trains_count": len(active_trains),
        "scheduled_blocks_count": len(state.scheduled_blocks),
        "tasks": [t.model_dump() for t in state.tasks],
        "assets": [a.model_dump() for a in state.assets],
    }


@app.get("/api/baseline")
def get_baseline():
    """Returns the uncoordinated baseline schedule with train conflicts."""
    blocks, metrics, conflicts = run_baseline_schedule(state.tasks, state.trains, state.safety_buffer_minutes)
    return {
        "blocks": [b.model_dump() for b in blocks],
        "metrics": metrics.model_dump(),
        "conflicts": conflicts,
    }


# -----------------------------------------------------------------------------
# Static Frontend Files Mount
# -----------------------------------------------------------------------------
frontend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))
if os.path.exists(frontend_dir):
    app.mount("/static", StaticFiles(directory=frontend_dir), name="static")

    @app.get("/")
    def serve_root():
        return FileResponse(os.path.join(frontend_dir, "index.html"))
