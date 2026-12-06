/**
 * Rail Nexus v2 - Client Application
 * Multi-Workspace Architecture with Role Selection Router (COA, TMS, SMMS, TDMS)
 */

window.currentRole = null;
window.currentUser = null;
window.authToken = null;
window.livePollTimer = null;
window.currentScenario = null;
window.currentBlocks = [];
window.currentTasks = [];
window.currentExplanations = {};
window.currentBenchmark = null;
window.currentBaseline = null;
window.currentJointOpportunities = [];

const DEPT_MAP = {
  'TDMS': 'Civil Engineering (P-Way)',
  'SMMS': 'Signalling & Telecom (S&T)',
  'TMS': 'Traction / OHE (Electrical)',
  'COA': 'Central Operations Authority'
};

async function apiFetch(url, options = {}) {
  const headers = Object.assign({}, options.headers || {});
  if (window.authToken) {
    headers['X-Rail-Role-Token'] = window.authToken;
  }
  const res = await fetch(url, Object.assign({}, options, { headers }));
  if (!res.ok) {
    let errMsg = `Request failed (${res.status})`;
    try {
      const errData = await res.json();
      if (errData && errData.detail) errMsg = errData.detail;
    } catch (_) {}
    throw new Error(errMsg);
  }
  return res;
}

function getPriorityTierBadge(task) {
  const level = task.priority_level || (task.is_emergency ? 'CRITICAL' : 'MEDIUM');
  const score = task.final_priority !== null && task.final_priority !== undefined
    ? Number(task.final_priority).toFixed(2)
    : (task.criticality * 0.45 + task.urgency * 0.35 + task.asset_impact * 0.2).toFixed(1);
  return `<span class="badge prio-badge-${level}">${score} • ${level}</span>`;
}

document.addEventListener('DOMContentLoaded', () => {
  initClock();
  loadInitialData();
});

function initClock() {
  const clockEl = document.getElementById('liveClock');
  function tick() {
    const now = new Date();
    if (clockEl) clockEl.innerText = now.toTimeString().split(' ')[0];
  }
  tick();
  setInterval(tick, 1000);
}

// -----------------------------------------------------------------------------
// Role Selection & Workspace Router (Backed by /api/auth/login)
// -----------------------------------------------------------------------------
async function selectRole(role, userName, userRole) {
  window.currentRole = role;
  window.currentUser = { name: userName, role: userRole };

  try {
    const authRes = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ role, user_name: userName, designation: userRole }),
    });
    if (authRes.ok) {
      const authData = await authRes.json();
      window.authToken = authData.token || null;
    }
  } catch (err) {
    console.warn('Auth login fallback:', err);
  }

  // Hide Landing, Show Workspace Container
  document.getElementById('landingScreen').classList.add('hidden');
  document.getElementById('workspaceContainer').classList.remove('hidden');

  // Update Header Badges
  const titleEl = document.getElementById('headerWorkspaceTitle');
  const dotEl = document.getElementById('headerDeptDot');
  const nameEl = document.getElementById('headerUserName');
  const roleEl = document.getElementById('headerUserRole');
  const avatarEl = document.getElementById('headerUserAvatar');

  if (titleEl) titleEl.innerText = `${role} Workspace • ${DEPT_MAP[role] || ''}`;
  if (nameEl) nameEl.innerText = userName;
  if (roleEl) roleEl.innerText = userRole;
  if (avatarEl) {
    const initials = userName.split(' ').map(n => n[0]).join('');
    avatarEl.innerText = initials;
  }

  // Update badge color
  if (dotEl) {
    dotEl.className = 'dept-indicator-dot';
    dotEl.classList.add(`dot-${role.toLowerCase()}`);
  }

  // Activate Workspace View
  document.getElementById('ws-COA').classList.add('hidden');
  document.getElementById('ws-DEPT').classList.add('hidden');

  if (role === 'COA') {
    document.getElementById('ws-COA').classList.remove('hidden');
    switchCoaTab('coa-overview');
  } else {
    document.getElementById('ws-DEPT').classList.remove('hidden');
    document.getElementById('deptRequestsTitle').innerText = `${DEPT_MAP[role]} Maintenance Requests`;
    document.getElementById('deptScheduleTitle').innerText = `${role} Confirmed Schedule`;
    populateDeptCrewsDropdown(role);
    const secSelect = document.getElementById('deptTaskSection');
    populateDeptAssetsDropdown(secSelect ? secSelect.value : 'SEC-GZB-ALJN');
    switchDeptTab('dept-requests');
  }

  startLivePolling();
  if (window.lucide) window.lucide.createIcons();
}

function returnToLanding() {
  window.currentRole = null;
  window.currentUser = null;
  window.authToken = null;
  if (window.livePollTimer) {
    clearInterval(window.livePollTimer);
    window.livePollTimer = null;
  }
  document.getElementById('workspaceContainer').classList.add('hidden');
  document.getElementById('landingScreen').classList.remove('hidden');
  closeExplainDrawer();
  if (window.lucide) window.lucide.createIcons();
}

// -----------------------------------------------------------------------------
// COA Tab Navigation
// -----------------------------------------------------------------------------
function switchCoaTab(tabId) {
  // Update subnav active button
  const ws = document.getElementById('ws-COA');
  ws.querySelectorAll('.tab-item').forEach(btn => btn.classList.remove('active'));
  ws.querySelectorAll('.coa-tab-pane').forEach(p => p.classList.remove('active'));

  if (event && event.currentTarget && event.currentTarget.classList) {
    event.currentTarget.classList.add('active');
  } else {
    const defaultBtn = ws.querySelector(`button[onclick*="${tabId}"]`);
    if (defaultBtn) defaultBtn.classList.add('active');
  }

  const targetPane = document.getElementById(`pane-${tabId}`);
  if (targetPane) targetPane.classList.add('active');

  // Trigger tab-specific renders
  if (tabId === 'coa-overview') {
    renderCoaOverviewLists();
  } else if (tabId === 'coa-timeline') {
    renderTimeline('coaTimelineTimeHeader', 'coaTimelineGrid', 'ALL');
  } else if (tabId === 'coa-requests') {
    renderCoaRequestsTable();
  } else if (tabId === 'coa-explain') {
    renderCoaExplainList();
  } else if (tabId === 'coa-assets') {
    renderAssetsHealthTable();
  } else if (tabId === 'coa-joint') {
    renderJointOpportunities();
  } else if (tabId === 'coa-reoptimize' && window.currentBenchmark) {
    initBenchmarkCharts(window.currentBenchmark);
  }

  if (window.lucide) window.lucide.createIcons();
}

// -----------------------------------------------------------------------------
// Department Tab Navigation (TMS, SMMS, TDMS)
// -----------------------------------------------------------------------------
function switchDeptTab(tabId) {
  const ws = document.getElementById('ws-DEPT');
  ws.querySelectorAll('.tab-item').forEach(btn => btn.classList.remove('active'));
  ws.querySelectorAll('.dept-tab-pane').forEach(p => p.classList.remove('active'));

  if (event && event.currentTarget && event.currentTarget.classList) {
    event.currentTarget.classList.add('active');
  } else {
    const defaultBtn = ws.querySelector(`button[onclick*="${tabId}"]`);
    if (defaultBtn) defaultBtn.classList.add('active');
  }

  const targetPane = document.getElementById(`pane-${tabId}`);
  if (targetPane) targetPane.classList.add('active');

  const dept = DEPT_MAP[window.currentRole];

  if (tabId === 'dept-requests') {
    renderDeptRequestsTable();
  } else if (tabId === 'dept-schedule') {
    renderTimeline('deptTimelineTimeHeader', 'deptTimelineGrid', 'ALL', dept);
  } else if (tabId === 'dept-why') {
    renderDeptExplainList();
  }

  if (window.lucide) window.lucide.createIcons();
}

// -----------------------------------------------------------------------------
// Data Fetching & Live Telemetry Polling
// -----------------------------------------------------------------------------
async function loadInitialData() {
  try {
    const scnRes = await apiFetch('/api/scenario');
    window.currentScenario = await scnRes.json();

    const baseRes = await apiFetch('/api/baseline');
    window.currentBaseline = await baseRes.json();

    await runOptimization();
    await fetchJointOpportunities();
    await pollLiveStatus();
  } catch (err) {
    console.error('Failed to load Rail Nexus data:', err);
  }
}

async function runOptimization(customWeights = null) {
  try {
    const payload = customWeights ? { weights: customWeights } : {};
    const res = await apiFetch('/api/optimize', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });

    const data = await res.json();
    applyOptimizationResponse(data);
  } catch (err) {
    console.error('Optimization failed:', err);
    if (window.currentRole && window.currentRole !== 'COA') {
      alert(err.message);
    }
  }
}

function applyOptimizationResponse(data) {
  window.currentBlocks = data.blocks;
  window.currentTasks = data.tasks;
  window.currentExplanations = data.explanations;
  window.currentBenchmark = data.benchmark;

  updateCoaKPIs(data.benchmark);
  renderCoaOverviewLists();
  renderCoaRequestsTable();
  renderAssetsHealthTable();
  renderDeptRequestsTable();
  fetchJointOpportunities();

  if (data.diff && data.diff.has_changes) {
    showDiffBanner(data.diff.summary, data.diff.reason);
  }

  if (window.lucide) window.lucide.createIcons();
}

async function fetchJointOpportunities() {
  try {
    const res = await apiFetch('/api/joint-opportunities');
    const data = await res.json();
    window.currentJointOpportunities = data.opportunities || [];
    const counter = document.getElementById('coaJointCounter');
    if (counter) counter.innerText = data.count || 0;
    renderJointOpportunities();
  } catch (e) {
    console.error('Failed to fetch joint opportunities:', e);
  }
}

async function pollLiveStatus() {
  try {
    const res = await apiFetch('/api/live-status');
    const live = await res.json();
    window.currentLiveStatus = live;

    const badgeText = document.getElementById('liveSyncText');
    if (badgeText) {
      badgeText.innerText = `LIVE • ${live.active_trains_count} Trains Active • ${live.total_tasks} Tasks`;
    }
    const trainBadge = document.getElementById('liveTrainCountBadge');
    if (trainBadge) {
      trainBadge.innerText = `${live.active_trains_count} In Transit`;
    }

    if (live.assets && window.currentScenario) {
      window.currentScenario.assets = live.assets;
    }

    // Detect newly submitted tasks from another role workspace
    if (live.tasks && live.tasks.length !== (window.currentTasks || []).length) {
      window.currentTasks = live.tasks;
      renderCoaRequestsTable();
      renderDeptRequestsTable();
    }
    renderCoaOverviewLists();
  } catch (err) {
    console.warn('Live telemetry poll skipped:', err);
  }
}

function startLivePolling() {
  if (window.livePollTimer) clearInterval(window.livePollTimer);
  pollLiveStatus();
  window.livePollTimer = setInterval(pollLiveStatus, 12000);
}

// -----------------------------------------------------------------------------
// COA Renders
// -----------------------------------------------------------------------------
function updateCoaKPIs(benchmark) {
  if (!benchmark) return;
  const opt = benchmark.optimized;
  const base = benchmark.baseline;

  document.getElementById('coaKpiTasks').innerText = opt.total_tasks;
  document.getElementById('coaKpiTasksSub').innerText = `${opt.completion_rate_percent}% Scheduled by Solver`;
  document.getElementById('coaKpiBlocks').innerText = opt.total_blocks_created;
  document.getElementById('coaKpiJointBlocks').innerText = `${opt.joint_blocks_count} Joint Multi-Dept Blocks`;

  document.getElementById('coaKpiConflicts').innerText = opt.train_conflicts;
  document.getElementById('coaKpiBaseConflicts').innerText = `vs ${base.train_conflicts} in Conventional Baseline`;

  document.getElementById('coaKpiHours').innerText = `${opt.total_block_hours}h`;
  document.getElementById('coaKpiHoursReduced').innerText = `${benchmark.block_hours_reduced} hrs saved via bundling`;

  document.getElementById('coaKpiJointHours').innerText = `${opt.joint_hours_saved}h`;
  document.getElementById('coaKpiEfficiency').innerText = `${opt.track_utilization_efficiency}%`;
  document.getElementById('coaKpiEfficiencyGain').innerText = `+${benchmark.efficiency_gain_percent}% vs Manual Booking`;

  // Update Benchmark Tab cards
  document.getElementById('bBaseConflicts').innerText = `${base.train_conflicts} Conflicts`;
  document.getElementById('bBaseDelay').innerText = `${base.estimated_passenger_delay_minutes} Minutes`;
  document.getElementById('bBaseHours').innerText = `${base.total_block_hours} hrs`;
  document.getElementById('bBaseEfficiency').innerText = `${base.track_utilization_efficiency}%`;

  document.getElementById('bOptConflicts').innerText = `${opt.train_conflicts} (100% Safe)`;
  document.getElementById('bOptDelay').innerText = `${opt.estimated_passenger_delay_minutes} Minutes (Protected)`;
  document.getElementById('bOptHours').innerText = `${opt.total_block_hours} hrs`;
  document.getElementById('bOptJoint').innerText = `${opt.joint_blocks_count} Joint Blocks`;
  document.getElementById('bOptEfficiency').innerText = `${opt.track_utilization_efficiency}%`;

  const reqCounter = document.getElementById('coaRequestCounter');
  if (reqCounter) reqCounter.innerText = opt.total_tasks;
}

function renderCoaOverviewLists() {
  const topList = document.getElementById('coaTopPrioritiesList');
  if (topList && window.currentTasks) {
    const sorted = [...window.currentTasks].sort((a, b) => (a.priority_rank || 999) - (b.priority_rank || 999));
    topList.innerHTML = sorted.slice(0, 5).map(t => `
      <div class="overview-row-item">
        <div>
          <div><strong class="font-mono">#${t.priority_rank || '-'} ${t.id}</strong> • ${t.title}</div>
          <div class="text-xs text-muted">${t.section_id.replace('SEC-', '')} • ${t.department.split(' ')[0]} • ML Risk: ${t.ml_risk_score ? Number(t.ml_risk_score).toFixed(1) : '5.0'}/10</div>
        </div>
        ${getPriorityTierBadge(t)}
      </div>
    `).join('');
  }

  const trainsList = document.getElementById('coaLiveTrainsList');
  if (trainsList) {
    const active = (window.currentLiveStatus && window.currentLiveStatus.active_trains_now) || [];
    if (active.length === 0) {
      trainsList.innerHTML = `<div class="text-sm text-muted" style="padding:10px;">Corridor currently in maintenance lull window (0 trains actively occupying sections at this minute).</div>`;
    } else {
      trainsList.innerHTML = active.slice(0, 5).map(tr => `
        <div class="overview-row-item">
          <div>
            <div><strong class="font-mono">${tr.train_number}</strong> • ${tr.name}</div>
            <div class="text-xs text-muted">Section: ${tr.section_id.replace('SEC-', '')} • Window: ${tr.window}</div>
          </div>
          <span class="badge badge-info">${tr.category}</span>
        </div>
      `).join('');
    }
  }
}

function renderAssetsHealthTable() {
  const tbody = document.getElementById('coaAssetsTableBody');
  const assets = (window.currentScenario && window.currentScenario.assets) || [];
  if (!tbody) return;

  tbody.innerHTML = assets.map(a => {
    const cond = Number(a.condition_score || 0);
    let barColor = '#10B981';
    let badgeClass = 'badge-success';
    if (a.health_status === 'CRITICAL' || cond < 40) {
      barColor = '#E11D48';
      badgeClass = 'badge-danger';
    } else if (a.health_status === 'DEGRADED' || cond < 65) {
      barColor = '#F59E0B';
      badgeClass = 'badge-warning';
    } else if (a.health_status === 'WATCH') {
      barColor = '#0284C7';
      badgeClass = 'badge-info';
    }

    return `
      <tr>
        <td><span class="font-mono font-bold">${a.asset_id}</span></td>
        <td><strong>${a.name}</strong></td>
        <td><span class="text-xs font-mono">${a.asset_type}</span></td>
        <td><span class="text-xs font-mono">${a.section_id.replace('SEC-', '')}</span></td>
        <td>${a.age_months} mo</td>
        <td>
          <div class="condition-bar-wrap">
            <div class="condition-bar-track">
              <div class="condition-bar-fill" style="width:${cond}%; background:${barColor};"></div>
            </div>
            <strong class="font-mono text-xs">${cond}/100</strong>
          </div>
        </td>
        <td><span class="badge ${badgeClass}">${a.health_status}</span></td>
        <td>${a.past_defect_count}</td>
        <td>${a.last_inspection_days}d ago</td>
      </tr>
    `;
  }).join('');
}

function renderCoaRequestsTable() {
  const tbody = document.getElementById('coaRequestsTableBody');
  const deptFilter = document.getElementById('coaDeptFilter') ? document.getElementById('coaDeptFilter').value : 'ALL';
  if (!tbody || !window.currentTasks) return;
  tbody.innerHTML = '';

  const filtered = [...window.currentTasks]
    .filter(t => deptFilter === 'ALL' || t.department === deptFilter)
    .sort((a, b) => (a.priority_rank || 999) - (b.priority_rank || 999));

  filtered.forEach(t => {
    const tr = document.createElement('tr');
    const mlRisk = t.ml_risk_score !== null && t.ml_risk_score !== undefined ? Number(t.ml_risk_score).toFixed(1) : '5.0';

    let statusBadge = `<span class="badge badge-success">Scheduled</span>`;
    if (t.is_emergency) statusBadge = `<span class="badge badge-danger">EMERGENCY</span>`;
    else if (t.status === 'Pending') statusBadge = `<span class="badge badge-warning">Pending Review</span>`;
    else if (t.status === 'Deferred') statusBadge = `<span class="badge badge-neutral">Deferred</span>`;

    let deptClass = 'tag-tdms';
    if (t.department.includes('Signalling')) deptClass = 'tag-smms';
    else if (t.department.includes('Traction')) deptClass = 'tag-tms';

    tr.innerHTML = `
      <td><span class="font-mono font-bold">#${t.priority_rank || '-'}</span></td>
      <td><span class="font-mono text-bold">${t.id}</span></td>
      <td><span class="badge ${deptClass}">${t.department.split(' ')[0]}</span></td>
      <td><span class="text-sm font-mono">${t.section_id.replace('SEC-', '')}</span></td>
      <td>
        <div style="font-weight:600;">${t.title}</div>
        <div class="text-muted text-xs">${t.recommended_crew ? `Rec. Crew: ${t.recommended_crew}` : (t.notes || '')}</div>
      </td>
      <td>${t.duration_hours}h</td>
      <td><span class="font-mono text-xs">${Number(t.criticality).toFixed(1)} / ${Number(t.urgency).toFixed(1)}</span></td>
      <td><span class="font-mono text-xs">${mlRisk}/10</span></td>
      <td>${getPriorityTierBadge(t)}</td>
      <td>${statusBadge}</td>
      <td>
        <button class="btn btn-outline btn-sm" onclick="openExplainDrawer('${t.id}')">
          <i data-lucide="help-circle"></i>
          <span>Explain</span>
        </button>
      </td>
    `;
    tbody.appendChild(tr);
  });

  if (window.lucide) window.lucide.createIcons();
}

function renderCoaExplainList() {
  const list = document.getElementById('coaExplainTaskList');
  if (!list || !window.currentTasks) return;
  list.innerHTML = '';

  const sorted = [...window.currentTasks].sort((a, b) => (a.priority_rank || 999) - (b.priority_rank || 999));
  sorted.forEach(t => {
    const item = document.createElement('div');
    item.className = 'task-select-item';
    const exp = window.currentExplanations[t.id];
    const score = t.final_priority !== null && t.final_priority !== undefined
      ? Number(t.final_priority).toFixed(2)
      : (exp ? exp.priority_score : '7.5');

    item.innerHTML = `
      <div class="tsi-header">
        <span class="font-mono font-bold">#${t.priority_rank || '-'} ${t.id}</span>
        <span class="badge badge-primary">${score}/10</span>
      </div>
      <div class="tsi-title">${t.title}</div>
      <div class="tsi-meta">${t.section_id.replace('SEC-', '')} • ${t.department.split(' ')[0]} • ${t.duration_hours}h</div>
    `;
    item.onclick = () => showExplainDetail(t.id, 'coaExplainDetailView');
    list.appendChild(item);
  });

  if (sorted.length > 0) {
    showExplainDetail(sorted[0].id, 'coaExplainDetailView');
  }
}

function renderJointOpportunities() {
  const grid = document.getElementById('coaJointGrid');
  if (!grid) return;
  grid.innerHTML = '';

  if (!window.currentJointOpportunities || window.currentJointOpportunities.length === 0) {
    grid.innerHTML = `<div class="panel-box text-muted">No cross-department joint block opportunities detected at this time.</div>`;
    return;
  }

  window.currentJointOpportunities.forEach(opp => {
    const card = document.createElement('div');
    card.className = 'joint-opp-card';
    card.innerHTML = `
      <div class="joint-opp-header">
        <div class="joint-opp-tag">⚡ JOINT OPPORTUNITY DETECTED</div>
        <span class="badge badge-success">+${opp.hours_saved}h Track Saved</span>
      </div>
      <div class="joint-section-title">${opp.section_name} (${opp.section_id.replace('SEC-', '')})</div>
      <p class="text-sm text-muted">Compatible tasks from two different departments can be scheduled inside a unified window:</p>
      
      <div class="joint-pair-box">
        <div class="joint-task-row">
          <span class="badge tag-tdms">${opp.task1.department.split(' ')[0]}</span>
          <span class="font-mono font-bold">${opp.task1.id}</span>: ${opp.task1.title} (${opp.task1.duration_hours}h)
        </div>
        <div class="joint-merge-icon"><i data-lucide="merge"></i></div>
        <div class="joint-task-row">
          <span class="badge tag-smms">${opp.task2.department.split(' ')[0]}</span>
          <span class="font-mono font-bold">${opp.task2.id}</span>: ${opp.task2.title} (${opp.task2.duration_hours}h)
        </div>
      </div>

      <div class="joint-opp-footer">
        <div class="joint-stats">
          <span>Combined Window: <strong>${opp.combined_duration_hours} hrs</strong></span>
          <span class="text-emerald">Separate Shutdowns: <strong>${opp.task1.duration_hours + opp.task2.duration_hours} hrs</strong></span>
        </div>
        <button class="btn btn-primary btn-sm" onclick="acceptJointOpp('${opp.id}')">
          <i data-lucide="check"></i>
          <span>${opp.is_active ? 'Already Merged' : 'Accept Joint Merge'}</span>
        </button>
      </div>
    `;
    grid.appendChild(card);
  });

  if (window.lucide) window.lucide.createIcons();
}

async function acceptJointOpp(oppId) {
  try {
    await apiFetch('/api/joint-opportunities/accept', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: oppId }),
    });
    await runOptimization();
    showDiffBanner(`Joint maintenance merge accepted for ${oppId}. Consolidated track block created with CP-SAT solver.`, 'Joint Maintenance');
  } catch (e) {
    console.error('Failed to accept joint merge:', e);
    alert(e.message);
  }
}

// -----------------------------------------------------------------------------
// Department Renders (TMS, SMMS, TDMS)
// -----------------------------------------------------------------------------
function renderDeptRequestsTable() {
  const tbody = document.getElementById('deptRequestsTableBody');
  if (!tbody || !window.currentRole || window.currentRole === 'COA') return;
  tbody.innerHTML = '';

  const dept = DEPT_MAP[window.currentRole];
  const deptTasks = (window.currentTasks || [])
    .filter(t => t.department === dept)
    .sort((a, b) => (a.priority_rank || 999) - (b.priority_rank || 999));

  if (deptTasks.length === 0) {
    tbody.innerHTML = `<tr><td colspan="10" class="text-muted" style="text-align:center; padding:24px;">No requests submitted yet. Click "Submit New Request" to create one.</td></tr>`;
    return;
  }

  deptTasks.forEach(t => {
    const tr = document.createElement('tr');
    let slotStr = 'Awaiting Optimization';
    if (t.scheduled_start_minute !== null && t.scheduled_start_minute !== undefined) {
      slotStr = `${formatMin(t.scheduled_start_minute)} – ${formatMin(t.scheduled_end_minute)}`;
    }

    let statusBadge = `<span class="badge badge-success">Scheduled</span>`;
    if (t.is_emergency) statusBadge = `<span class="badge badge-danger">EMERGENCY</span>`;
    else if (t.status === 'Pending') statusBadge = `<span class="badge badge-warning">Pending</span>`;
    else if (t.status === 'Deferred') statusBadge = `<span class="badge badge-neutral">Deferred</span>`;

    const mlRisk = t.ml_risk_score !== null && t.ml_risk_score !== undefined ? Number(t.ml_risk_score).toFixed(1) : '5.0';

    tr.innerHTML = `
      <td><span class="font-mono font-bold">#${t.priority_rank || '-'}</span></td>
      <td><span class="font-mono font-bold">${t.id}</span></td>
      <td><span class="font-mono text-sm">${t.section_id.replace('SEC-', '')}</span></td>
      <td>
        <div style="font-weight:600;">${t.title}</div>
        <div class="text-muted text-xs">${t.notes || ''}</div>
      </td>
      <td>${t.duration_hours}h</td>
      <td>${getPriorityTierBadge(t)}</td>
      <td><span class="font-mono text-xs">${mlRisk}/10</span></td>
      <td><span class="font-mono text-sm text-primary">${slotStr}</span></td>
      <td>${statusBadge}</td>
      <td>
        <button class="btn btn-outline btn-sm" onclick="openExplainDrawer('${t.id}')">
          <i data-lucide="help-circle"></i>
          <span>Why This Slot?</span>
        </button>
      </td>
    `;
    tbody.appendChild(tr);
  });

  if (window.lucide) window.lucide.createIcons();
}

function renderDeptExplainList() {
  const list = document.getElementById('deptExplainTaskList');
  if (!list || !window.currentRole || window.currentRole === 'COA') return;
  list.innerHTML = '';

  const dept = DEPT_MAP[window.currentRole];
  const deptTasks = (window.currentTasks || [])
    .filter(t => t.department === dept)
    .sort((a, b) => (a.priority_rank || 999) - (b.priority_rank || 999));

  deptTasks.forEach(t => {
    const item = document.createElement('div');
    item.className = 'task-select-item';
    const exp = window.currentExplanations[t.id];
    const score = t.final_priority !== null && t.final_priority !== undefined
      ? Number(t.final_priority).toFixed(2)
      : (exp ? exp.priority_score : '7.5');

    item.innerHTML = `
      <div class="tsi-header">
        <span class="font-mono font-bold">#${t.priority_rank || '-'} ${t.id}</span>
        <span class="badge badge-primary">${score}/10</span>
      </div>
      <div class="tsi-title">${t.title}</div>
      <div class="tsi-meta">${t.section_id.replace('SEC-', '')} • ${t.duration_hours}h</div>
    `;
    item.onclick = () => showExplainDetail(t.id, 'deptExplainDetailView');
    list.appendChild(item);
  });

  if (deptTasks.length > 0) {
    showExplainDetail(deptTasks[0].id, 'deptExplainDetailView');
  }
}

function populateDeptCrewsDropdown(role) {
  const select = document.getElementById('deptTaskCrew');
  if (!select || !window.currentScenario) return;
  select.innerHTML = '<option value="">Auto-Recommend Optimal Crew (Recommended)</option>';

  const dept = DEPT_MAP[role];
  const crews = window.currentScenario.crews.filter(c => c.department === dept);

  crews.forEach(c => {
    const opt = document.createElement('option');
    opt.value = c.id;
    opt.innerText = `${c.name} (${c.base_station})`;
    select.appendChild(opt);
  });
}

function populateDeptAssetsDropdown(sectionId) {
  const select = document.getElementById('deptTaskAsset');
  if (!select || !window.currentScenario) return;
  const assets = window.currentScenario.assets || [];
  const sorted = [...assets].sort((a, b) => {
    const aMatch = a.section_id === sectionId ? 0 : 1;
    const bMatch = b.section_id === sectionId ? 0 : 1;
    return aMatch - bMatch;
  });

  select.innerHTML = '<option value="">General Section Infrastructure (No Specific Asset)</option>';
  sorted.forEach(a => {
    const opt = document.createElement('option');
    opt.value = a.asset_id;
    const tag = a.section_id === sectionId ? '[Section Match] ' : `[${a.section_id.replace('SEC-', '')}] `;
    opt.innerText = `${tag}${a.asset_id} • ${a.name} (Cond: ${a.condition_score}/100 - ${a.health_status})`;
    select.appendChild(opt);
  });
}

// -----------------------------------------------------------------------------
// Department Task Submission (100% Automatic Priority Engine)
// -----------------------------------------------------------------------------
async function handleDeptSubmitTask(e) {
  e.preventDefault();
  const dept = DEPT_MAP[window.currentRole];
  const title = document.getElementById('deptTaskTitle').value;
  const section_id = document.getElementById('deptTaskSection').value;
  const asset_id = document.getElementById('deptTaskAsset').value || null;
  const maintenance_type = document.getElementById('deptTaskType').value;
  const duration_hours = parseFloat(document.getElementById('deptTaskDuration').value);
  const defect_severity = parseFloat(document.getElementById('deptTaskDefectSeverity').value);
  const days_overdue = parseInt(document.getElementById('deptTaskDaysOverdue').value, 10);
  const inspection_due = document.getElementById('deptTaskInspectionDue').value === 'true';
  const crew_id = document.getElementById('deptTaskCrew').value || null;
  const notes = document.getElementById('deptTaskNotes').value;

  try {
    const res = await apiFetch('/api/tasks/submit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        title,
        department: dept,
        section_id,
        duration_hours,
        asset_id,
        maintenance_type,
        defect_severity,
        days_overdue,
        inspection_due,
        crew_id,
        power_block_required: (dept.includes('Traction')),
        traffic_block_required: true,
        notes,
      }),
    });

    const data = await res.json();
    const assess = data.assessment || {};
    const rankStr = data.task && data.task.priority_rank ? `#${data.task.priority_rank}` : '-';
    alert(
      `Task ${data.task.id} Queued & Auto-Assessed!\n` +
      `• Final Priority: ${assess.final_priority}/10 (${assess.priority_level}) — Rank ${rankStr}\n` +
      `• Criticality: ${assess.criticality} | Urgency: ${assess.urgency} | Impact: ${assess.asset_impact} | ML Risk: ${assess.ml_risk_score}\n` +
      `• Recommended Crew: ${assess.recommended_crew || 'Auto-assigned'}`
    );
    document.getElementById('deptSubmitForm').reset();
    populateDeptAssetsDropdown(document.getElementById('deptTaskSection').value);

    // Refresh scenario & queue (COA optimizer remains COA-only; live-status updates queue immediately)
    const scnRes = await apiFetch('/api/scenario');
    window.currentScenario = await scnRes.json();
    window.currentTasks = window.currentScenario.tasks || [];
    renderDeptRequestsTable();
    renderCoaRequestsTable();
    await pollLiveStatus();
    switchDeptTab('dept-requests');
  } catch (err) {
    console.error('Failed to submit department task:', err);
    alert(`Submission error: ${err.message}`);
  }
}

async function handleDeptEmergencySubmit(e) {
  e.preventDefault();
  const dept = DEPT_MAP[window.currentRole];
  const title = document.getElementById('deptEmgTitle').value;
  const section_id = document.getElementById('deptEmgSection').value;
  const duration_hours = parseFloat(document.getElementById('deptEmgDuration').value);
  const notes = document.getElementById('deptEmgNotes').value;

  try {
    const res = await apiFetch('/api/emergency', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        title,
        department: dept,
        section_id,
        duration_hours,
        criticality: 10.0,
        urgency: 10.0,
        asset_impact: 9.5,
        notes,
      }),
    });

    const data = await res.json();
    applyOptimizationResponse(data);
    alert(`Emergency Escalated! COA has immediately re-optimized the corridor schedule.`);
    switchDeptTab('dept-requests');
  } catch (err) {
    console.error('Failed to submit emergency:', err);
  }
}

// -----------------------------------------------------------------------------
// Explainability Detail Helper
// -----------------------------------------------------------------------------
function showExplainDetail(taskId, containerId) {
  const container = document.getElementById(containerId);
  const exp = window.currentExplanations[taskId];
  const task = window.currentTasks.find(t => t.id === taskId);
  if (!container || !exp || !task) return;

  const bd = exp.priority_breakdown || {};
  const mlScore = task.ml_risk_score !== null && task.ml_risk_score !== undefined
    ? Number(task.ml_risk_score).toFixed(1)
    : (exp.ml_risk_score !== null && exp.ml_risk_score !== undefined ? Number(exp.ml_risk_score).toFixed(1) : 'N/A');
  const mlFactors = exp.ml_contributing_factors || [];

  container.innerHTML = `
    <div class="exp-detail-header">
      <div>
        <span class="badge badge-primary">${task.id}</span>
        ${task.priority_rank ? `<span class="badge prio-badge-${task.priority_level || 'MEDIUM'}">Rank #${task.priority_rank} • ${task.priority_level || ''}</span>` : ''}
        <h3 class="exp-title">${task.title}</h3>
        <span class="text-sm text-muted">${task.section_id.replace('SEC-', '')} • ${task.department}</span>
      </div>
      <div class="exp-score-pill">
        <span class="score-num">${task.final_priority ? Number(task.final_priority).toFixed(2) : exp.priority_score}</span>
        <span class="score-label">AUTO PRIORITY</span>
      </div>
    </div>

    <!-- Factor decomposition -->
    <div class="exp-section">
      <h4>1. Automatic Priority &amp; ML Risk Decomposition (1–10)</h4>
      <p class="text-sm text-muted mb-2">${task.priority_explanation || exp.priority_rationale}</p>
      
      <div class="factor-grid">
        <div class="factor-box">
          <span class="fb-label">Criticality (${bd.criticality_weight || 45}%)</span>
          <strong class="fb-val text-primary">${bd.criticality_points || 0} pts</strong>
          <span class="text-xs text-muted">Raw: ${Number(task.criticality).toFixed(1)}/10</span>
        </div>
        <div class="factor-box">
          <span class="fb-label">Urgency (${bd.urgency_weight || 35}%)</span>
          <strong class="fb-val text-warning">${bd.urgency_points || 0} pts</strong>
          <span class="text-xs text-muted">Raw: ${Number(task.urgency).toFixed(1)}/10</span>
        </div>
        <div class="factor-box">
          <span class="fb-label">Asset Impact (${bd.asset_impact_weight || 20}%)</span>
          <strong class="fb-val text-emerald">${bd.asset_impact_points || 0} pts</strong>
          <span class="text-xs text-muted">Raw: ${Number(task.asset_impact).toFixed(1)}/10</span>
        </div>
      </div>

      <div class="ml-factors-box">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
          <strong class="text-sm">DecisionTree ML Failure Risk Forecast</strong>
          <span class="badge badge-info font-mono">${mlScore} / 10</span>
        </div>
        ${mlFactors.length > 0 ? mlFactors.map(f => `
          <div class="ml-factor-row">
            <span>${f.factor} (${f.plain_language || ''})</span>
            <strong class="font-mono">${f.contribution || ''}</strong>
          </div>
        `).join('') : '<div class="text-xs text-muted">Evaluated from corridor asset vintage, overdue margin, and defect frequency.</div>'}
        <div class="text-xs text-muted" style="margin-top:8px;">
          <strong>Assigned Crew:</strong> ${exp.crew_assigned || task.recommended_crew || 'Auto-assigned'}
          ${(exp.resource_assigned || task.recommended_resource) ? ` • <strong>Machinery:</strong> ${exp.resource_assigned || task.recommended_resource}` : ''}
        </div>
      </div>
    </div>

    <!-- Slot selection -->
    <div class="exp-section">
      <h4>2. Time Slot Selection Justification</h4>
      <div class="slot-callout">
        <strong>Scheduled Window:</strong> ${exp.scheduled_slot}
      </div>
      <p class="text-sm mt-2">${exp.slot_selection_rationale}</p>
    </div>

    <!-- Joint maintenance -->
    ${exp.joint_maintenance_partner ? `
      <div class="exp-section">
        <h4 class="text-emerald">3. Joint Maintenance Benefit</h4>
        <div class="joint-callout">${exp.joint_maintenance_benefit}</div>
      </div>
    ` : ''}

    <!-- Cleared trains -->
    <div class="exp-section">
      <h4>4. Passenger Trains Protected</h4>
      <ul class="train-clearance-list">
        ${(exp.trains_avoided || []).slice(0, 4).map(tr => `<li>🛡️ Cleared: ${tr}</li>`).join('')}
      </ul>
    </div>

    <!-- Hard constraints -->
    <div class="exp-section">
      <h4>5. Hard Constraints Satisfied</h4>
      <ul class="constraint-check-list">
        ${exp.constraints_satisfied.map(c => `<li>✓ ${c}</li>`).join('')}
      </ul>
    </div>
  `;

  if (window.lucide) window.lucide.createIcons();
}

function openExplainDrawer(taskId) {
  const drawer = document.getElementById('explainDrawer');
  showExplainDetail(taskId, 'drawerBody');
  const task = window.currentTasks.find(t => t.id === taskId);
  if (task) document.getElementById('drawerTaskTitle').innerText = `${task.id}: ${task.title}`;
  drawer.classList.add('open');
}

function closeExplainDrawer() {
  const drawer = document.getElementById('explainDrawer');
  if (drawer) drawer.classList.remove('open');
}

// -----------------------------------------------------------------------------
// Scenario & Outage Handlers (COA)
// -----------------------------------------------------------------------------
function openEmergencyModal() { document.getElementById('emergencyModal').classList.remove('hidden'); }
function closeEmergencyModal() { document.getElementById('emergencyModal').classList.add('hidden'); }

async function handleCoaEmergencySubmit(e) {
  e.preventDefault();
  const title = document.getElementById('coaEmgTitle').value;
  const department = document.getElementById('coaEmgDept').value;
  const section_id = document.getElementById('coaEmgSection').value;
  const duration_hours = parseFloat(document.getElementById('coaEmgDuration').value);
  const notes = document.getElementById('coaEmgNotes').value;

  closeEmergencyModal();

  try {
    const res = await apiFetch('/api/emergency', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        title,
        department,
        section_id,
        duration_hours,
        criticality: 10.0,
        urgency: 10.0,
        asset_impact: 9.5,
        notes,
      }),
    });

    const data = await res.json();
    applyOptimizationResponse(data);
    switchCoaTab('coa-timeline');
  } catch (err) {
    console.error('Failed to submit emergency:', err);
    alert(err.message);
  }
}

function openOutageModal() { document.getElementById('outageModal').classList.remove('hidden'); }
function closeOutageModal() { document.getElementById('outageModal').classList.add('hidden'); }

async function applySectionOutage() {
  const sec = document.getElementById('outageSection').value;
  const sStart = parseInt(document.getElementById('outageStart').value);
  const sEnd = parseInt(document.getElementById('outageEnd').value);
  closeOutageModal();

  try {
    const res = await apiFetch('/api/whatif', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        unavailable_section_id: sec,
        outage_start_minute: sStart,
        outage_end_minute: sEnd,
      }),
    });
    const data = await res.json();
    applyOptimizationResponse(data);
    switchCoaTab('coa-timeline');
  } catch (err) {
    console.error('Failed to apply outage:', err);
    alert(err.message);
  }
}

function openCrewModal() { document.getElementById('crewModal').classList.remove('hidden'); }
function closeCrewModal() { document.getElementById('crewModal').classList.add('hidden'); }

async function applyCrewShortage() {
  const crew_id = document.getElementById('crewDisableSelect').value;
  closeCrewModal();

  try {
    const res = await apiFetch('/api/whatif', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        disabled_crew_ids: [crew_id],
      }),
    });
    const data = await res.json();
    applyOptimizationResponse(data);
    switchCoaTab('coa-reoptimize');
  } catch (err) {
    console.error('Failed to apply crew shortage:', err);
    alert(err.message);
  }
}

async function resetCorridorScenario() {
  if (!confirm('Reset persisted tasks, outages, and crew restrictions back to default synthetic corridor data?')) {
    return;
  }
  try {
    await apiFetch('/api/reset', { method: 'POST' });
    await loadInitialData();
    showDiffBanner('Scenario and SQLite persisted state restored to default corridor baseline.', 'Scenario Reset');
  } catch (err) {
    console.error('Reset failed:', err);
    alert(err.message);
  }
}

function openWeightsModal() { document.getElementById('weightsModal').classList.remove('hidden'); }
function closeWeightsModal() { document.getElementById('weightsModal').classList.add('hidden'); }

function updateWeightSliders() {
  const c = document.getElementById('wCritSlider').value;
  const u = document.getElementById('wUrgSlider').value;
  const i = document.getElementById('wImpactSlider').value;
  document.getElementById('wCritVal').innerText = `${c}%`;
  document.getElementById('wUrgVal').innerText = `${u}%`;
  document.getElementById('wImpactVal').innerText = `${i}%`;
}

async function applyCustomWeights() {
  const c = parseInt(document.getElementById('wCritSlider').value) / 100;
  const u = parseInt(document.getElementById('wUrgSlider').value) / 100;
  const i = parseInt(document.getElementById('wImpactSlider').value) / 100;
  closeWeightsModal();

  await runOptimization({ criticality: c, urgency: u, asset_impact: i });
  switchCoaTab('coa-requests');
}

// -----------------------------------------------------------------------------
// Diff Banner Helpers
// -----------------------------------------------------------------------------
function showDiffBanner(summary, title = 'DYNAMIC RE-OPTIMIZATION APPLIED') {
  const banner = document.getElementById('diffBanner');
  if (!banner) return;
  document.getElementById('diffTitle').innerText = title.toUpperCase();
  document.getElementById('diffSummary').innerText = summary;
  banner.classList.remove('hidden');
}

function dismissDiffBanner() {
  const banner = document.getElementById('diffBanner');
  if (banner) banner.classList.add('hidden');
}
