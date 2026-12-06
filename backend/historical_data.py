"""
Rail Nexus - Historical Maintenance Data Generator
Synthesizes 150-300 past maintenance logs per task type across the Delhi-Kanpur trunk corridor.
Generates realistic feature distributions for training the explainable ML risk model:
  - days_overdue: Days beyond scheduled maintenance interval (0 - 60)
  - criticality: Asset safety defect severity (1.0 - 10.0)
  - asset_age_months: Age of track asset / equipment (6 - 180 months)
  - past_defect_count: Number of defect flags recorded in last 12 months (0 - 12)
  - corridor_traffic_density: Daily train transit factor (0.5 - 1.0)
Labels:
  - did_escalate_to_emergency: Binary indicator (0/1)
  - delay_caused_minutes: Consequential delay to train operations (0 - 180 mins)
  - risk_score: Normalized composite failure risk score (1.0 - 10.0)
"""

import random
from typing import List, Dict, Any
import numpy as np
import pandas as pd


TASK_ARCHETYPES = [
    {
        "type": "Track Tamping & Alignment",
        "department": "Civil Engineering (P-Way)",
        "base_criticality": 8.0,
        "urgency_factor": 1.2,
        "wear_rate": 1.1,
    },
    {
        "type": "Ballast Deep Screening",
        "department": "Civil Engineering (P-Way)",
        "base_criticality": 7.5,
        "urgency_factor": 0.9,
        "wear_rate": 1.3,
    },
    {
        "type": "Rail Destressing & Thermite Welding",
        "department": "Civil Engineering (P-Way)",
        "base_criticality": 9.0,
        "urgency_factor": 1.4,
        "wear_rate": 1.0,
    },
    {
        "type": "Axle Counter & Point Machine Overhaul",
        "department": "Signalling & Telecom (S&T)",
        "base_criticality": 7.8,
        "urgency_factor": 1.3,
        "wear_rate": 0.8,
    },
    {
        "type": "Electronic Interlocking Software Patch",
        "department": "Signalling & Telecom (S&T)",
        "base_criticality": 8.5,
        "urgency_factor": 1.5,
        "wear_rate": 0.5,
    },
    {
        "type": "25kV OHE Contact Wire Tensioning",
        "department": "Traction / OHE (Electrical)",
        "base_criticality": 8.2,
        "urgency_factor": 1.1,
        "wear_rate": 1.2,
    },
]


def generate_historical_maintenance_records(records_per_type: int = 250, seed: int = 42) -> List[Dict[str, Any]]:
    """
    Generates ~1,500 realistic synthetic historical maintenance records with deterministic reproducibility.
    """
    rng = np.random.RandomState(seed)
    py_rnd = random.Random(seed)
    records = []

    record_id = 1000
    for archetype in TASK_ARCHETYPES:
        for _ in range(records_per_type):
            record_id += 1
            # Features
            days_overdue = float(rng.exponential(scale=14.0))  # Most on time or slightly overdue, tail up to 50+
            days_overdue = min(60.0, max(0.0, days_overdue))

            base_crit = archetype["base_criticality"]
            criticality = float(np.clip(rng.normal(loc=base_crit, scale=1.1), 1.0, 10.0))

            asset_age_months = float(rng.uniform(6.0, 180.0))  # 6 months to 15 years

            # Defect count correlated with asset age and wear rate
            expected_defects = (asset_age_months / 30.0) * archetype["wear_rate"] + (days_overdue / 15.0)
            past_defect_count = int(np.clip(rng.poisson(lam=max(0.5, expected_defects)), 0, 15))

            corridor_traffic_density = float(rng.uniform(0.65, 0.98))  # Trunk route density

            # Ground truth failure risk mechanics (explainable domain physics)
            raw_risk = (
                0.35 * criticality
                + 0.25 * (days_overdue / 6.0)
                + 0.20 * (past_defect_count * 0.7)
                + 0.10 * (asset_age_months / 20.0)
                + 0.10 * (corridor_traffic_density * 10.0)
            )
            # Add stochastic noise
            noise = rng.normal(0, 0.4)
            risk_score = round(float(np.clip(raw_risk + noise, 1.0, 10.0)), 2)

            # Did escalate to emergency block?
            # Higher probability when risk_score > 7.5 or days_overdue > 35
            escalation_prob = 1.0 / (1.0 + np.exp(-(risk_score - 7.2) * 1.5))
            did_escalate = 1 if py_rnd.random() < escalation_prob else 0

            # Delay caused in minutes
            if did_escalate:
                delay_minutes = round(float(rng.uniform(30.0, 150.0) * (corridor_traffic_density ** 1.5)), 1)
            else:
                delay_minutes = round(float(max(0.0, rng.normal(loc=5.0, scale=8.0))), 1)

            records.append({
                "record_id": f"HIST-LOG-{record_id}",
                "task_type": archetype["type"],
                "department": archetype["department"],
                "days_overdue": round(days_overdue, 1),
                "criticality": round(criticality, 1),
                "asset_age_months": round(asset_age_months, 1),
                "past_defect_count": past_defect_count,
                "corridor_traffic_density": round(corridor_traffic_density, 2),
                "did_escalate_to_emergency": did_escalate,
                "delay_caused_minutes": delay_minutes,
                "risk_score": risk_score,
            })

    return records


def get_historical_dataframe() -> pd.DataFrame:
    """Returns historical records as a pandas DataFrame."""
    records = generate_historical_maintenance_records()
    return pd.DataFrame(records)


if __name__ == "__main__":
    df = get_historical_dataframe()
    print(f"Generated {len(df)} historical maintenance records.")
    print("Feature summary:")
    print(df[["days_overdue", "criticality", "asset_age_months", "past_defect_count", "corridor_traffic_density", "risk_score"]].describe())
