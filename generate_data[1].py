"""
Rail Nexus - Dynamic Synthetic Data Generator
Generates realistic Indian Railways corridor data (sections, trains, tasks, crews, machinery)
with configurable traffic density, task backlog, and corridor length.
Can export to JSON or CSV for analysis and testing.

Usage:
  python generate_data.py --tasks 20 --trains 14 --density high --export-json scenario.json --export-csv data/
"""

import argparse
import json
import os
import random
import numpy as np
import pandas as pd
from typing import List, Dict, Any


DEPARTMENTS = [
    "Civil Engineering (P-Way)",
    "Signalling & Telecom (S&T)",
    "Traction / OHE (Electrical)"
]

SECTIONS_CONFIG = [
    {"id": "SEC-NDLS-GZB", "code": "NDLS-GZB", "name": "New Delhi - Ghaziabad Section", "from": "NDLS", "to": "GZB", "km": 28.0, "speed": 110, "tracks": 4},
    {"id": "SEC-GZB-ALJN", "code": "GZB-ALJN", "name": "Ghaziabad - Aligarh Section", "from": "GZB", "to": "ALJN", "km": 106.0, "speed": 130, "tracks": 2},
    {"id": "SEC-ALJN-TDL", "code": "ALJN-TDL", "name": "Aligarh - Tundla Section", "from": "ALJN", "to": "TDL", "km": 78.0, "speed": 130, "tracks": 2},
    {"id": "SEC-TDL-ETW", "code": "TDL-ETW", "name": "Tundla - Etawah Section", "from": "TDL", "to": "ETW", "km": 92.0, "speed": 130, "tracks": 2},
    {"id": "SEC-ETW-CNB", "code": "ETW-CNB", "name": "Etawah - Kanpur Central Section", "from": "ETW", "to": "CNB", "km": 139.0, "speed": 130, "tracks": 2},
]

TASK_CATALOG = {
    "Civil Engineering (P-Way)": [
        ("Continuous Track Tamping & Alignment Rectification", 2.5, "RES-CSM-44", False, True, ["Signalling & Telecom (S&T)", "Traction / OHE (Electrical)"]),
        ("Deep Screening of Ballast Bed using BCM", 3.5, "RES-BCM-12", False, True, ["Signalling & Telecom (S&T)"]),
        ("Long Welded Rail (LWR) Destressing & Thermite Welding", 3.0, "RES-USFD-03", False, True, ["Signalling & Telecom (S&T)"]),
        ("Turnout Heavy Sleeper Replacement & Gauge Plate Fitting", 3.0, "RES-CSM-44", False, True, ["Signalling & Telecom (S&T)"]),
        ("Ultrasonic Rail Flaw Detection (USFD) Trolley Run", 2.0, "RES-USFD-03", False, True, ["Signalling & Telecom (S&T)"]),
        ("Fishplate Greasing & Fastener Tightening Block", 1.5, None, False, True, ["Signalling & Telecom (S&T)", "Traction / OHE (Electrical)"]),
    ],
    "Signalling & Telecom (S&T)": [
        ("Digital Axle Counter Calibration & Point Overhaul", 2.0, "RES-SNT-TEST-02", False, True, ["Civil Engineering (P-Way)", "Traction / OHE (Electrical)"]),
        ("Electronic Interlocking (EI) Software Patch & Fallback Test", 2.0, "RES-SNT-TEST-02", False, True, ["Civil Engineering (P-Way)"]),
        ("Audio Frequency Track Circuit (AFTC) Tuning", 2.0, None, False, True, ["Civil Engineering (P-Way)"]),
        ("Colour Light Signal LED Unit Upgrades & Visibility Test", 2.0, None, False, True, ["Civil Engineering (P-Way)", "Traction / OHE (Electrical)"]),
        ("Point Machine Lubrication & Stroke Margin Testing", 1.5, None, False, True, ["Civil Engineering (P-Way)"]),
    ],
    "Traction / OHE (Electrical)": [
        ("25kV OHE Contact Wire Tensioning & Insulator Washing", 2.5, "RES-SPTW-09", True, True, ["Civil Engineering (P-Way)", "Signalling & Telecom (S&T)"]),
        ("Corrosion Assessment & Cantilever Bracket Overhaul", 2.0, "RES-SPTW-09", True, True, []),
        ("Traction Substation Feeder Breaker & Neutral Section Service", 2.5, None, True, True, []),
        ("Tree Canopy Trimming & Hazardous Branch Clearing near 25kV", 2.0, "RES-SPTW-09", True, True, []),
        ("Catenary Dropper Re-Spacing & Current Collector Check", 2.0, "RES-SPTW-09", True, True, ["Civil Engineering (P-Way)"]),
    ]
}

TRAIN_NAMES = [
    ("22436", "Vande Bharat Express (NDLS-BSB)", "Vande Bharat", 1, 130),
    ("12302", "Howrah Rajdhani Express", "Rajdhani Express", 1, 130),
    ("12004", "Lucknow Swarna Shatabdi", "Shatabdi Express", 1, 130),
    ("12424", "Dibrugarh Rajdhani Express", "Rajdhani Express", 1, 130),
    ("20802", "Magadh Express", "Mail / Express", 2, 110),
    ("12418", "Prayagraj Express", "Mail / Express", 2, 110),
    ("14056", "Brahmaputra Mail", "Mail / Express", 2, 100),
    ("12802", "Purushottam Express", "Mail / Express", 2, 110),
    ("12560", "Shiv Ganga Express", "Mail / Express", 2, 110),
    ("12398", "Mahabodhi Express", "Mail / Express", 2, 110),
    ("BOXN-6021", "Coal Freight (Dadri to Rosa)", "Freight (Goods)", 3, 75),
    ("BCNHL-4109", "Fertilizer Freight Rake", "Freight (Goods)", 3, 75),
    ("CONCOR-8812", "Container Special (Dadri DFC)", "Freight (Goods)", 3, 80),
    ("BTPN-3304", "Petroleum Tanker Rake (Mathura Link)", "Freight (Goods)", 3, 70),
    ("RO-RO-9011", "Roll-on Roll-off Auto Special", "Freight (Goods)", 3, 75),
]


def generate_trains(num_trains: int = 12) -> List[Dict[str, Any]]:
    selected = TRAIN_NAMES[:min(num_trains, len(TRAIN_NAMES))]
    trains = []

    # Spread train start times across 24h (0 to 1440 mins)
    for idx, (number, name, category, priority, speed) in enumerate(selected):
        # Base departure window (morning peak, afternoon lull, evening peak, night)
        if priority == 1:
            base_time = random.choice([360, 390, 980, 1020]) + random.randint(-15, 15)
        elif priority == 2:
            base_time = random.choice([480, 720, 840, 1260, 1350]) + random.randint(-20, 20)
        else:
            base_time = random.randint(60, 1200)

        current_min = max(0, min(1300, base_time))
        transits = []

        # Generate transit time through corridor sections in sequence
        for sec in SECTIONS_CONFIG:
            # Transit duration in minutes based on distance and speed
            transit_duration = int((sec["km"] / speed) * 60) + random.randint(2, 8)
            entry = current_min
            exit_time = min(1440, entry + transit_duration)

            transits.append({
                "section_id": sec["id"],
                "entry_minute": entry,
                "exit_minute": exit_time,
            })
            # Station dwell time (5-15 mins) before next section
            current_min = exit_time + random.randint(5, 15)

        trains.append({
            "train_number": number,
            "name": name,
            "category": category,
            "priority_rank": priority,
            "speed_kmh": speed,
            "transits": transits,
        })

    return trains


def generate_tasks(num_tasks: int = 15) -> List[Dict[str, Any]]:
    tasks = []
    task_id_counter = 101

    crews_map = {
        "Civil Engineering (P-Way)": ["CREW-ENG-01", "CREW-ENG-02", "CREW-ENG-03", "CREW-ENG-04"],
        "Signalling & Telecom (S&T)": ["CREW-SNT-01", "CREW-SNT-02", "CREW-SNT-03"],
        "Traction / OHE (Electrical)": ["CREW-TRX-01", "CREW-TRX-02"],
    }

    dept_cycle = DEPARTMENTS * ((num_tasks // 3) + 2)

    for i in range(num_tasks):
        dept = dept_cycle[i]
        sec = random.choice(SECTIONS_CONFIG)
        catalog_item = random.choice(TASK_CATALOG[dept])
        title, base_dur, res_id, power_block, traffic_block, joint_compat = catalog_item

        # Beta distributions for realistic multi-criteria scores (mostly 6.0 to 9.5)
        criticality = round(float(np.clip(np.random.beta(5, 2) * 10, 3.0, 10.0)), 1)
        urgency = round(float(np.clip(np.random.beta(4, 2) * 10, 3.0, 10.0)), 1)
        asset_impact = round(float(np.clip(np.random.beta(5, 2.5) * 10, 4.0, 10.0)), 1)

        crew_id = random.choice(crews_map[dept])
        pref_start = random.choice([60, 120, 180, 240, 420, 480, 720, 780, 840, 1020, 1260])

        dept_code = "ENG" if "Civil" in dept else ("SNT" if "Signalling" in dept else "TRX")
        task_id = f"TASK-{dept_code}-{task_id_counter}"
        task_id_counter += 1

        tasks.append({
            "id": task_id,
            "title": title,
            "department": dept,
            "section_id": sec["id"],
            "duration_hours": base_dur,
            "criticality": criticality,
            "urgency": urgency,
            "asset_impact": asset_impact,
            "crew_id": crew_id,
            "resource_id": res_id,
            "power_block_required": power_block,
            "traffic_block_required": traffic_block,
            "joint_compatible_with": joint_compat,
            "preferred_start_minute": pref_start,
            "status": "Pending",
            "is_emergency": False,
            "notes": f"Generated backlog task on {sec['code']}. Criticality {criticality}, Urgency {urgency}.",
        })

    return tasks


def generate_scenario(num_tasks: int = 15, num_trains: int = 12) -> Dict[str, Any]:
    sections = SECTIONS_CONFIG
    trains = generate_trains(num_trains)
    tasks = generate_tasks(num_tasks)

    scenario = {
        "corridor": "Northern & North Central Railway (Delhi - Kanpur Trunk Corridor)",
        "sections": sections,
        "trains": trains,
        "tasks": tasks,
    }
    return scenario


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Rail Nexus Synthetic Data Generator")
    parser.add_argument("--tasks", type=int, default=15, help="Number of maintenance tasks to generate")
    parser.add_argument("--trains", type=int, default=12, help="Number of trains on corridor timetable")
    parser.add_argument("--export-json", type=str, default="synthetic_scenario.json", help="Export to JSON filepath")
    parser.add_argument("--export-csv", type=str, default="", help="Directory to export CSV files")
    args = parser.parse_args()

    print(f"Generating synthetic scenario with {args.tasks} tasks and {args.trains} trains...")
    data = generate_scenario(args.tasks, args.trains)

    # 1. Export JSON
    if args.export_json:
        out_dir = os.path.dirname(args.export_json)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(args.export_json, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        print(f"Saved JSON scenario to: {args.export_json}")

    # 2. Export CSV
    if args.export_csv:
        os.makedirs(args.export_csv, exist_ok=True)
        # Tasks CSV
        df_tasks = pd.DataFrame(data["tasks"])
        df_tasks.to_csv(os.path.join(args.export_csv, "tasks.csv"), index=False)

        # Trains CSV
        df_trains = pd.DataFrame([{
            "train_number": t["train_number"],
            "name": t["name"],
            "category": t["category"],
            "priority_rank": t["priority_rank"],
            "speed_kmh": t["speed_kmh"]
        } for t in data["trains"]])
        df_trains.to_csv(os.path.join(args.export_csv, "trains.csv"), index=False)

        # Sections CSV
        df_sections = pd.DataFrame(data["sections"])
        df_sections.to_csv(os.path.join(args.export_csv, "sections.csv"), index=False)

        print(f"Saved CSV tables (tasks.csv, trains.csv, sections.csv) into: {args.export_csv}")

    print("Synthetic data generation complete!")
