"""
Rail Nexus - Automatic Priority Assessment Engine
Analyzes railway maintenance, asset, corridor, train, crew and historical maintenance data
to automatically determine the multi-criteria priority for every maintenance task.

Departments submit ONLY the raw maintenance requirement.
Rail Nexus automatically calculates:
  1. Criticality (35% Asset Criticality, 25% Defect Severity, 20% Section Criticality, 10% Failure History, 10% Asset Condition Risk)
  2. Urgency (40% Days Overdue, 25% Inspection Status, 20% Defect Severity, 15% Failure History)
  3. Asset Impact (30% Asset Criticality, 25% Traffic Density, 20% Section Criticality, 15% Condition Risk, 10% Traffic Importance)
  4. ML Risk (Interpretable DecisionTree risk model on historical defect logs)
  5. Final Priority Score (80% Base Priority + 20% ML Risk, Emergency = 10.0)
  6. Priority Ranking & Level (CRITICAL: 8-10, HIGH: 6-7.99, MEDIUM: 4-5.99, LOW: 0-3.99)
  7. Automatic Resource and Crew Recommendation
  8. Plain-language operational explainability for railway controllers and CRS auditors.
"""

import logging
from typing import Dict, Tuple, Any, List, Optional
from models import (
    MaintenanceTask,
    PriorityWeights,
    Asset,
    CorridorSection,
    Crew,
    Resource,
    Department,
)

logger = logging.getLogger("rail_nexus.priority")


def calculate_criticality(
    task: MaintenanceTask,
    asset: Optional[Asset] = None,
    section: Optional[CorridorSection] = None,
) -> float:
    """
    Step 2: Criticality represents how serious the maintenance issue is for safety and infrastructure.
    Formula:
      criticality = 0.35 * asset_crit + 0.25 * defect_sev + 0.20 * section_crit + 0.10 * fail_hist + 0.10 * cond_risk
    Scale: 1.0 - 10.0 (Emergency = 10.0)
    """
    if task.is_emergency or getattr(task, "emergency", False):
        return 10.0

    asset_crit = asset.criticality if asset else getattr(task, "criticality", 7.0)
    defect_sev = getattr(task, "defect_severity", 5.0)
    sec_crit = section.section_criticality if section else 8.0

    fail_hist = asset.failure_history if asset else 1
    failure_history_score = min(10.0, max(0.0, fail_hist * 2.0))

    cond_score = asset.condition_score if asset else getattr(task, "asset_condition", 80.0)
    # Condition risk increases as asset condition worsens (100 -> 0 risk, 0 -> 10 risk)
    condition_risk = max(0.0, min(10.0, (100.0 - cond_score) / 10.0))

    raw_crit = (
        0.35 * asset_crit
        + 0.25 * defect_sev
        + 0.20 * sec_crit
        + 0.10 * failure_history_score
        + 0.10 * condition_risk
    )
    return round(max(1.0, min(10.0, raw_crit)), 2)


def calculate_urgency(
    task: MaintenanceTask,
    asset: Optional[Asset] = None,
) -> float:
    """
    Step 3: Urgency represents how quickly the task must be addressed before escalation.
    Formula:
      urgency = 0.40 * overdue_score + 0.25 * inspection_score + 0.20 * defect_sev + 0.15 * fail_hist
    Scale: 1.0 - 10.0 (Emergency = 10.0)
    """
    if task.is_emergency or getattr(task, "emergency", False):
        return 10.0

    overdue_days = getattr(task, "days_overdue", 0) or 0
    # Overdue score scales up to 10 at 30+ days overdue
    overdue_score = min(10.0, max(0.0, (overdue_days / 30.0) * 10.0))

    insp_due = getattr(task, "inspection_due", False)
    if insp_due:
        inspection_score = 10.0
    else:
        inspection_score = min(8.0, (overdue_days / 15.0) * 8.0)

    defect_sev = getattr(task, "defect_severity", 5.0)
    fail_hist = asset.failure_history if asset else 1
    failure_history_score = min(10.0, max(0.0, fail_hist * 2.0))

    raw_urg = (
        0.40 * overdue_score
        + 0.25 * inspection_score
        + 0.20 * defect_sev
        + 0.15 * failure_history_score
    )
    return round(max(1.0, min(10.0, raw_urg)), 2)


def calculate_asset_impact(
    task: MaintenanceTask,
    asset: Optional[Asset] = None,
    section: Optional[CorridorSection] = None,
) -> float:
    """
    Step 4: Asset Impact represents operational hazard to corridor traffic flow and passenger movement.
    Formula:
      asset_impact = 0.30 * asset_crit + 0.25 * traffic_density_score + 0.20 * section_crit + 0.15 * cond_risk + 0.10 * traffic_importance
    Scale: 1.0 - 10.0 (Emergency = 10.0)
    """
    if task.is_emergency or getattr(task, "emergency", False):
        return 10.0

    asset_crit = asset.criticality if asset else getattr(task, "asset_impact", 7.0)
    traffic_density = section.traffic_density if section else 0.85
    traffic_density_score = min(10.0, max(0.0, traffic_density * 10.0))
    sec_crit = section.section_criticality if section else 8.0

    cond_score = asset.condition_score if asset else getattr(task, "asset_condition", 80.0)
    condition_risk = max(0.0, min(10.0, (100.0 - cond_score) / 10.0))

    pax_level = getattr(section, "passenger_traffic_level", "HIGH") if section else "HIGH"
    freight_level = getattr(section, "freight_traffic_level", "HIGH") if section else "HIGH"
    if pax_level == "HIGH" and freight_level == "HIGH":
        traffic_importance = 10.0
    elif pax_level == "HIGH":
        traffic_importance = 8.5
    elif freight_level == "HIGH":
        traffic_importance = 7.0
    else:
        traffic_importance = 5.0

    raw_impact = (
        0.30 * asset_crit
        + 0.25 * traffic_density_score
        + 0.20 * sec_crit
        + 0.15 * condition_risk
        + 0.10 * traffic_importance
    )
    return round(max(1.0, min(10.0, raw_impact)), 2)


def get_priority_level(score: float) -> str:
    """Step 7: Categorizes numeric score into standard railway priority levels."""
    if score >= 8.0:
        return "CRITICAL"
    elif score >= 6.0:
        return "HIGH"
    elif score >= 4.0:
        return "MEDIUM"
    return "LOW"


def recommend_crew_and_resource(
    task: MaintenanceTask,
    crews: Optional[List[Crew]] = None,
    resources: Optional[List[Resource]] = None,
    asset: Optional[Asset] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Step 9: Automatic Resource/Crew Recommendation.
    Identifies suitable available crews and specialized machinery matching
    department, required skills, availability, and lowest current workload.
    """
    selected_crew_id = task.crew_id if task.crew_id else None
    selected_res_id = task.resource_id if task.resource_id else None

    # Recommend crew if not assigned
    if not selected_crew_id and crews:
        matching_crews = [c for c in crews if c.department == task.department and c.is_available]
        if matching_crews:
            # Sort by lowest current_load, then matching base location if available
            matching_crews.sort(key=lambda c: getattr(c, "current_load", 0))
            selected_crew_id = matching_crews[0].id

    # Recommend resource if not assigned
    if not selected_res_id and resources:
        matching_res = [r for r in resources if r.department == task.department and r.is_available]
        if matching_res:
            selected_res_id = matching_res[0].id

    return selected_crew_id, selected_res_id


def generate_plain_language_explanation(
    task: MaintenanceTask,
    criticality: float,
    urgency: float,
    asset_impact: float,
    ml_risk: float,
    final_priority: float,
    priority_level: str,
    asset: Optional[Asset] = None,
    section: Optional[CorridorSection] = None,
) -> str:
    """Step 10: Produces plain-language justification explaining the automatic evaluation."""
    if task.is_emergency or getattr(task, "emergency", False):
        return (
            f"CRITICAL emergency priority (10.0/10) automatically triggered: Immediate safety threat "
            f"detected on corridor section {task.section_id}. Preempts routine maintenance and requires immediate track occupancy."
        )

    reasons = []
    cond_score = asset.condition_score if asset else getattr(task, "asset_condition", 80.0)
    if cond_score < 40:
        reasons.append(f"severely degraded asset condition ({int(cond_score)}/100)")
    elif cond_score < 70:
        reasons.append(f"degraded asset wear condition ({int(cond_score)}/100)")

    overdue = getattr(task, "days_overdue", 0) or 0
    if overdue >= 30:
        reasons.append(f"overdue statutory maintenance interval by {int(overdue)} days")
    elif overdue > 0:
        reasons.append(f"{int(overdue)} days past scheduled inspection")

    if getattr(task, "defect_severity", 5.0) >= 7.5:
        reasons.append(f"severe defect classification ({getattr(task, 'defect_severity', 5.0)}/10)")

    sec_name = section.name if section else task.section_id
    traffic_dense = section.traffic_density if section else 0.85
    if traffic_dense >= 0.85:
        reasons.append(f"high traffic trunk corridor ({sec_name})")

    if not reasons:
        reasons.append("routine inspection standards and regular corridor monitoring")

    reasons_str = ", ".join(reasons)
    return (
        f"{priority_level} priority ({final_priority:.2f}/10) determined automatically due to {reasons_str}. "
        f"Historical pattern analysis forecasts asset failure risk at {ml_risk:.1f}/10."
    )


def assess_task_priority(
    task: MaintenanceTask,
    asset: Optional[Asset] = None,
    section: Optional[CorridorSection] = None,
    crews: Optional[List[Crew]] = None,
    resources: Optional[List[Resource]] = None,
) -> Dict[str, Any]:
    """
    Executes full automatic priority assessment pipeline for a single maintenance task.
    Returns complete structured payload with all calculated factors, final score, and explanation.
    """
    crit = calculate_criticality(task, asset, section)
    urg = calculate_urgency(task, asset)
    impact = calculate_asset_impact(task, asset, section)

    # ML Risk score from DecisionTree historical model
    ml_risk = 5.0
    try:
        from ml_risk_model import get_ml_risk_score
        score, _ = get_ml_risk_score(task)
        if score > 0.0:
            ml_risk = score
    except Exception as e:
        logger.debug(f"ML risk fallback: {e}")
        ml_risk = round((crit + urg) / 2.0, 1)

    if task.is_emergency or getattr(task, "emergency", False):
        crit = 10.0
        urg = 10.0
        impact = 10.0
        ml_risk = 10.0
        base_prio = 10.0
        final_prio = 10.0
    else:
        # Step 6: Final Priority Formula
        base_prio = round(0.45 * crit + 0.35 * urg + 0.20 * impact, 2)
        final_prio = round(0.80 * base_prio + 0.20 * ml_risk, 2)

    final_prio = round(max(1.0, min(10.0, final_prio)), 2)
    level = get_priority_level(final_prio)

    rec_crew, rec_res = recommend_crew_and_resource(task, crews, resources, asset)

    explanation = generate_plain_language_explanation(
        task, crit, urg, impact, ml_risk, final_prio, level, asset, section
    )

    # Populate task fields directly
    task.criticality = crit
    task.urgency = urg
    task.asset_impact = impact
    task.base_priority = base_prio
    task.ml_risk_score = ml_risk
    task.final_priority = final_prio
    task.priority_level = level
    task.recommended_crew = rec_crew
    task.recommended_resource = rec_res
    task.priority_explanation = explanation

    if not task.crew_id and rec_crew:
        task.crew_id = rec_crew
    if not task.resource_id and rec_res:
        task.resource_id = rec_res

    return {
        "task_id": task.id,
        "task_title": task.title,
        "department": task.department.value if hasattr(task.department, "value") else str(task.department),
        "section_id": task.section_id,
        "criticality": crit,
        "urgency": urg,
        "asset_impact": impact,
        "ml_risk_score": ml_risk,
        "base_priority": base_prio,
        "final_priority": final_prio,
        "priority_level": level,
        "priority_rank": getattr(task, "priority_rank", None),
        "recommended_crew": rec_crew,
        "recommended_resource": rec_res,
        "explanation": explanation,
    }


def rank_tasks_by_priority(
    tasks: List[MaintenanceTask],
    assets_map: Optional[Dict[str, Asset]] = None,
    sections_map: Optional[Dict[str, CorridorSection]] = None,
    crews_map: Optional[Dict[str, Crew]] = None,
    resources_map: Optional[Dict[str, Resource]] = None,
) -> List[MaintenanceTask]:
    """
    Step 8: Calculates priority for all tasks, sorts descending (Highest -> Lowest),
    and assigns Priority Rank 1, 2, 3...
    Guarantees that Emergency tasks rank 1.
    """
    crews_list = list(crews_map.values()) if crews_map else None
    resources_list = list(resources_map.values()) if resources_map else None

    # 1. Assess priority for every task
    for t in tasks:
        asset = assets_map.get(t.asset_id) if (assets_map and t.asset_id) else None
        section = sections_map.get(t.section_id) if (sections_map and t.section_id) else None
        assess_task_priority(t, asset, section, crews_list, resources_list)

    # 2. Sort descending: Emergency first, then highest final_priority
    sorted_tasks = sorted(
        tasks,
        key=lambda t: (
            1 if (t.is_emergency or getattr(t, "emergency", False)) else 0,
            t.final_priority if t.final_priority is not None else 0.0,
        ),
        reverse=True,
    )

    # 3. Assign priority rank
    for rank, t in enumerate(sorted_tasks, start=1):
        t.priority_rank = rank

    return sorted_tasks


# -----------------------------------------------------------------------------
# Backward-Compatible calculate_priority_score wrapper
# -----------------------------------------------------------------------------
def calculate_priority_score(
    task: MaintenanceTask,
    weights: PriorityWeights = PriorityWeights(),
) -> Tuple[float, str, Dict[str, float], str]:
    """
    Backward-compatible wrapper used by existing tests, explainability drawer, and OR-Tools optimizer.
    Returns: (score, category, breakdown, rationale)
    """
    # If task has not been assessed yet, run automatic assessment
    if getattr(task, "final_priority", None) is None:
        assess_task_priority(task)

    score = task.final_priority if task.final_priority is not None else 7.0
    level = task.priority_level or get_priority_level(score)

    category_map = {
        "CRITICAL": "CRITICAL / SAFETY-MANDATE",
        "HIGH": "HIGH PRIORITY",
        "MEDIUM": "MEDIUM PRIORITY",
        "LOW": "LOW / ROUTINE",
    }
    category = "EMERGENCY / IMMEDIATE" if (task.is_emergency or getattr(task, "emergency", False)) else category_map.get(level, "HIGH PRIORITY")

    # Decompose breakdown
    w_sum = weights.criticality + weights.urgency + weights.asset_impact
    w_crit = weights.criticality / w_sum if w_sum > 0 else 0.45
    w_urg = weights.urgency / w_sum if w_sum > 0 else 0.35
    w_impact = weights.asset_impact / w_sum if w_sum > 0 else 0.20

    breakdown = {
        "criticality_raw": round(task.criticality, 1),
        "criticality_weight": round(w_crit * 100, 1),
        "criticality_points": round(w_crit * task.criticality, 2),
        "urgency_raw": round(task.urgency, 1),
        "urgency_weight": round(w_urg * 100, 1),
        "urgency_points": round(w_urg * task.urgency, 2),
        "asset_impact_raw": round(task.asset_impact, 1),
        "asset_impact_weight": round(w_impact * 100, 1),
        "asset_impact_points": round(w_impact * task.asset_impact, 2),
        "ml_risk_raw": round(task.ml_risk_score if task.ml_risk_score else 5.0, 1),
        "ml_risk_weight": 20.0,
        "ml_risk_points": round(0.20 * (task.ml_risk_score if task.ml_risk_score else 5.0), 2),
    }

    rationale = task.priority_explanation or generate_plain_language_explanation(
        task, task.criticality, task.urgency, task.asset_impact,
        task.ml_risk_score or 5.0, score, level
    )

    return score, category, breakdown, rationale
