"""
Rail Nexus - Data Models
Pydantic schemas representing railway corridor assets, trains, maintenance tasks,
optimization requests, explainability payloads, and benchmark comparisons.
"""

from enum import Enum
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


class Department(str, Enum):
    ENGINEERING = "Civil Engineering (P-Way)"
    SIGNALLING = "Signalling & Telecom (S&T)"
    TRACTION = "Traction / OHE (Electrical)"


class TrainCategory(str, Enum):
    VANDE_BHARAT = "Vande Bharat"
    RAJDHANI = "Rajdhani Express"
    SHATABDI = "Shatabdi Express"
    MAIL_EXPRESS = "Mail / Express"
    FREIGHT = "Freight (Goods)"


class TaskStatus(str, Enum):
    PENDING = "Pending"
    SCHEDULED = "Scheduled"
    EMERGENCY = "Emergency"
    DEFERRED = "Deferred"
    CONFLICT = "Conflict (Baseline)"


class HealthStatus(str, Enum):
    GOOD = "GOOD"
    WATCH = "WATCH"
    DEGRADED = "DEGRADED"
    CRITICAL = "CRITICAL"


class CorridorSection(BaseModel):
    id: str
    code: str
    name: str
    from_station: str
    to_station: str
    distance_km: float
    tracks: int = 2
    max_speed_kmh: int = 130
    section_id: Optional[str] = None
    section_name: Optional[str] = None
    length_km: Optional[float] = None
    track_count: Optional[int] = None
    line_speed_kmh: Optional[int] = None
    traffic_density: float = 0.85
    passenger_traffic_level: str = "HIGH"
    freight_traffic_level: str = "HIGH"
    section_criticality: float = 8.0

    def model_post_init(self, __context):
        if self.section_id is None:
            self.section_id = self.id
        if self.section_name is None:
            self.section_name = self.name
        if self.length_km is None:
            self.length_km = self.distance_km
        if self.track_count is None:
            self.track_count = self.tracks
        if self.line_speed_kmh is None:
            self.line_speed_kmh = self.max_speed_kmh


class Asset(BaseModel):
    asset_id: str
    asset_type: str
    section_id: str
    age_months: int = 36
    condition_score: float = 80.0  # 0 to 100
    health_status: HealthStatus = HealthStatus.GOOD
    criticality: float = 7.0       # 1 to 10
    last_inspection_days: int = 14
    past_defect_count: int = 1     # 0 to 10
    failure_history: int = 1       # 0 to 5


class TrainTransit(BaseModel):
    section_id: str
    entry_minute: int  # Minute of the day (0 - 1440)
    exit_minute: int   # Minute of the day (0 - 1440)


class Train(BaseModel):
    train_number: str
    name: str
    category: TrainCategory
    priority_rank: int  # 1 = Highest (Vande Bharat/Rajdhani), 2 = Mail/Exp, 3 = Freight
    speed_kmh: int
    transits: List[TrainTransit]
    train_name: Optional[str] = None

    def model_post_init(self, __context):
        if self.train_name is None:
            self.train_name = self.name


class Crew(BaseModel):
    id: str
    name: str
    department: Department
    base_station: str
    max_shift_hours: float = 8.0
    is_available: bool = True
    crew_id: Optional[str] = None
    crew_name: Optional[str] = None
    base_location: Optional[str] = None
    skill_type: str = "GENERAL"
    available_start_minute: int = 0
    available_end_minute: int = 1440
    current_load: int = 0

    def model_post_init(self, __context):
        if self.crew_id is None:
            self.crew_id = self.id
        if self.crew_name is None:
            self.crew_name = self.name
        if self.base_location is None:
            self.base_location = self.base_station


class Resource(BaseModel):
    id: str
    name: str
    department: Department
    is_available: bool = True
    resource_id: Optional[str] = None
    resource_name: Optional[str] = None
    resource_type: str = "HEAVY_MACHINERY"
    base_location: str = "Ghaziabad"
    available_start_minute: int = 0
    available_end_minute: int = 1440
    availability_status: str = "AVAILABLE"

    def model_post_init(self, __context):
        if self.resource_id is None:
            self.resource_id = self.id
        if self.resource_name is None:
            self.resource_name = self.name


class MaintenanceTask(BaseModel):
    id: str
    title: str
    department: Department
    section_id: str
    duration_hours: float
    criticality: float = 7.0
    urgency: float = 7.0
    asset_impact: float = 7.0
    crew_id: str = ""
    resource_id: Optional[str] = None
    power_block_required: bool = False   # Requires 25kV OHE power de-energized
    traffic_block_required: bool = True  # Requires track closed to train traffic
    joint_compatible_with: List[Department] = []
    preferred_start_minute: Optional[int] = None
    scheduled_start_minute: Optional[int] = None
    scheduled_end_minute: Optional[int] = None
    status: TaskStatus = TaskStatus.PENDING
    is_emergency: bool = False
    notes: Optional[str] = None
    days_overdue: int = 0
    asset_age_months: Optional[int] = None
    past_defect_count: Optional[int] = None
    task_id: Optional[str] = None
    maintenance_type: Optional[str] = None
    asset_id: Optional[str] = None
    inspection_due: bool = False
    defect_severity: float = 5.0
    asset_condition: float = 80.0
    required_crew_type: Optional[str] = None
    required_resource_type: Optional[str] = None
    joint_compatible_departments: List[str] = []
    emergency: bool = False
    base_priority: Optional[float] = None
    ml_risk_score: Optional[float] = None
    final_priority: Optional[float] = None
    priority_level: Optional[str] = None
    priority_rank: Optional[int] = None
    recommended_crew: Optional[str] = None
    recommended_resource: Optional[str] = None
    priority_explanation: Optional[str] = None

    def model_post_init(self, __context):
        if self.task_id is None:
            self.task_id = self.id
        if self.emergency:
            self.is_emergency = True
        elif self.is_emergency:
            self.emergency = True


class PriorityWeights(BaseModel):
    criticality: float = 0.45
    urgency: float = 0.35
    asset_impact: float = 0.20
    ml_risk: Optional[float] = None


class TaskExplanation(BaseModel):
    task_id: str
    priority_score: float
    priority_category: str
    priority_breakdown: Dict[str, float]
    priority_rationale: str
    scheduled_slot: Optional[str] = None
    start_minute: Optional[int] = None
    end_minute: Optional[int] = None
    slot_selection_rationale: str
    trains_avoided: List[str]
    safety_buffer_minutes: int
    joint_maintenance_partner: Optional[str] = None
    joint_maintenance_benefit: Optional[str] = None
    crew_assigned: str
    resource_assigned: Optional[str] = None
    constraints_satisfied: List[str]
    ml_risk_score: Optional[float] = None
    ml_contributing_factors: Optional[List[Dict[str, Any]]] = None


class ScheduledBlock(BaseModel):
    block_id: str
    section_id: str
    start_minute: int
    end_minute: int
    start_time_str: str
    end_time_str: str
    duration_hours: float
    tasks: List[str]  # Task IDs sharing this block
    departments: List[str]
    is_joint_block: bool = False
    power_block_active: bool = False
    traffic_block_active: bool = True
    color: str = "#00e5ff"


class BenchmarkMetrics(BaseModel):
    total_tasks: int
    tasks_completed: int
    completion_rate_percent: float
    total_blocks_created: int
    total_block_hours: float
    train_conflicts: int
    joint_blocks_count: int
    joint_hours_saved: float
    estimated_passenger_delay_minutes: int
    track_utilization_efficiency: float


class ComparisonResult(BaseModel):
    baseline: BenchmarkMetrics
    optimized: BenchmarkMetrics
    conflicts_eliminated: int
    block_hours_reduced: float
    delay_minutes_saved: int
    efficiency_gain_percent: float


class ScheduleDiff(BaseModel):
    has_changes: bool
    summary: str
    new_tasks: List[str] = []
    shifted_tasks: List[Dict[str, Any]] = []
    unaffected_tasks: List[str] = []
    reason: str = "Initial optimization"


class OptimizationResponse(BaseModel):
    success: bool
    timestamp: str
    status_message: str
    blocks: List[ScheduledBlock]
    tasks: List[MaintenanceTask]
    explanations: Dict[str, TaskExplanation]
    benchmark: ComparisonResult
    diff: Optional[ScheduleDiff] = None
    scenario_metadata: Dict[str, Any]
