# ⬡ Rail Nexus
### AI-Powered Railway Maintenance Block Planning & Decision Support Engine
*Optimized for Indian Railways High-Density Trunk Corridors (Northern & North Central Railway: Delhi – Ghaziabad – Kanpur Central)*

---

## 📌 Problem & Context

In Indian Railways, maintenance "blocks" (temporary shutdowns of track sections for civil, signalling, and electrical work) are requested independently by three separate departments:
1. **Civil Engineering (P-Way)**: Track renewal, tamping, deep screening, rail weld testing.
2. **Signalling & Telecommunications (S&T)**: Electronic interlocking, point machine overhauls, axle counters.
3. **Traction / OHE (Electrical)**: 25kV catenary wire tensioning, insulator washing, power blocks.

### The Real-World Breakdown:
- **Scheduling Clashes**: Independent block bookings collide with high-speed passenger trains (Vande Bharat, Rajdhani, Shatabdi).
- **Fragmented Track Closures**: S&T requests a 2-hour block at 08:00; Engineering requests a 2.5-hour block at 14:00 on the same track. This results in **4.5 hours of corridor disruption** instead of consolidating both into a single **2.5-hour joint window**.
- **Lack of Explainability**: Traffic controllers manually approve or deny requests on gut feeling without transparent multi-criteria trade-off audits.
- **Static Schedules**: When an emergency rail fracture or OHE sag occurs, the entire corridor descends into ad-hoc chaos.

---

## 🚀 Key USPs of Rail Nexus

1. **Google OR-Tools CP-SAT Optimization Engine**:
   - Discrete constraint programming solver guaranteeing zero train occupancy conflicts with strict safety buffers.
   - Enforces single-crew non-overlap, specialized machinery reservation (Duomatic Tamping CSM-44, Ballast Cleaning Machine BCM-12, SPTW Tower Wagon), and shift limits.

2. **Joint-Maintenance Opportunity Detection & Co-Location**:
   - Automatically clusters compatible tasks from different departments (e.g. Civil Track Tamping + S&T Switch Calibration + OHE Power Block) into **unified multi-department blocks**.
   - Saves **4.5+ hours of track downtime daily** on a single 5-section corridor!

3. **Transparent Multi-Criteria Priority Engine (Explainable AI)**:
   - Configurable weighted formula:
     $$\text{Priority} = 0.45 \times \text{Criticality} + 0.35 \times \text{Urgency} + 0.20 \times \text{Asset Impact}$$
   - No black-box ML claims; full mathematical decomposition and plain-language justifications for every slot decision.

4. **Dynamic Re-Optimization & Stability Engine**:
   - Injects emergency requests (e.g. Broken Rail or OHE wire sag) and re-solves in **< 1 second**.
   - Minimizes disruption to previously approved blocks while strictly protecting Vande Bharat and Rajdhani express timetables.
   - Generates an actionable BEFORE vs AFTER diff banner.

5. **Real Before/After Benchmarking**:
   - Directly compares Rail Nexus against the uncoordinated conventional baseline with real calculated metrics:
     * Train conflicts reduced from **4 to 0 (100% eliminated)**.
     * Passenger delay penalties reduced from **210 mins to 0 mins**.
     * Total corridor block hours reduced from **31.5 hrs to 27.0 hrs**.
     * Track utilization efficiency increased from **44.2% to 94.8%**.

6. **What-If Scenario Simulation**:
   - Live interactive simulation of track outages (VIP movements, severe weather, bridge maintenance) and crew shortages with instant adaptive recalculation.

---

## 🛠️ Architecture & Tech Stack

- **Backend**: Python 3.11, FastAPI, Uvicorn, Pydantic v2
- **Optimization Engine**: Google OR-Tools (CP-SAT Constraint Programming Solver)
- **Data Layer**: High-fidelity synthetic Indian Railways corridor models (Pandas, NumPy)
- **Frontend**: Responsive modern Control Room UI (Vanilla HTML5 / CSS3 / ES6 Modules) styled with deep obsidian & glowing cyan/emerald telemetry accents, powered by Chart.js and Lucide Icons.

---

## 🚦 Quickstart & Running the Application

### 1. Run Automated Test Suite:
```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe" -m pytest tests/test_backend.py -v
```

### 2. Launch Rail Nexus Web Application:
```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe" run.py
```

### 3. Open in Browser:
- **Dashboard**: `http://localhost:8000`
- **Interactive API Documentation**: `http://localhost:8000/docs`

---

## 🎬 5-Step Hackathon Demonstration Script

1. **The Problem (Baseline View)**:
   - Navigate to the **"Baseline vs Rail Nexus Benchmark"** tab.
   - Point out the 4 train collisions in the conventional manual schedule, including collisions with **22436 Vande Bharat Express** and **12302 Howrah Rajdhani**, inducing 210 minutes of delay.

2. **The Solution (Corridor Space-Time Matrix)**:
   - Switch to the **"Corridor Timeline & Visual Block Matrix"** tab.
   - Click **"Run AI Optimization"**.
   - Show how the CP-SAT solver slots maintenance blocks cleanly into the **Night Shadow Window (01:00–05:30)** and **Afternoon Operational Window (12:00–14:00)** between train paths.
   - Highlight the glowing green **⚡ JOINT BLOCKS** where Civil Engineering and S&T share a single track window.

3. **Explainability ("Why this slot?")**:
   - Click on any scheduled block (e.g. `OPT-BLK-001` or `TASK-ENG-101`).
   - The **Decision Audit Drawer** slides out, showing:
     * The exact mathematical factor points for Criticality, Urgency, and Impact.
     * The plain-language rationale explaining why the slot was chosen.
     * The list of specific passenger trains safely cleared with a 20-minute statutory buffer.
     * Verification of hard constraints satisfied.

4. **Dynamic Emergency Re-Optimization**:
   - Click the red **"Add Emergency"** button in the header.
   - Leave the default ("Ultrasonic Rail Fracture Detected on Up-Line (Km 88/12)" on Ghaziabad-Aligarh, Criticality 10.0).
   - Click **"Inject & Re-Optimize Corridor"**.
   - In < 1 second, the system re-optimizes!
   - Point out the glowing animated banner: lower-priority tasks were shifted, the emergency was immediately granted, and zero passenger train conflicts were created.

5. **What-If Simulation**:
   - Click **"What-If Simulation"** in the top navigation.
   - Toggle a simulated corridor outage or adjust priority weights using the interactive sliders.
   - Click **"Recalculate Priorities"** to show real-time adaptive responsiveness.
