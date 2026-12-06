/**
 * Rail Nexus - Space-Time Corridor Matrix Visualizer
 * Renders 24-hour time axis, train transit trajectories, and maintenance blocks.
 * Supports both Master view (COA) and Department-scoped views (TMS, SMMS, TDMS).
 */

function renderTimeline(headerId = 'coaTimelineTimeHeader', gridId = 'coaTimelineGrid', sectionFilter = 'ALL', deptFilter = null) {
  const timeHeader = document.getElementById(headerId);
  const grid = document.getElementById(gridId);

  if (!timeHeader || !grid || !window.currentScenario) return;

  const totalMinutes = 1440;

  // 1. Build Time Axis Header (00:00 to 24:00)
  timeHeader.innerHTML = '';
  const spacer = document.createElement('div');
  spacer.className = 'timeline-header-spacer';
  spacer.innerText = 'CORRIDOR SECTION';
  timeHeader.appendChild(spacer);

  for (let h = 0; h < 24; h++) {
    const slot = document.createElement('div');
    slot.className = 'time-slot-label';
    slot.innerText = `${h.toString().padStart(2, '0')}:00`;
    timeHeader.appendChild(slot);
  }

  // 2. Build Section Rows
  grid.innerHTML = '';
  const sections = window.currentScenario.sections.filter(s => sectionFilter === 'ALL' || s.id === sectionFilter);
  const trains = window.currentScenario.trains || [];
  let blocks = window.currentBlocks || [];
  const tasks = window.currentTasks || [];

  // If department scoped, filter blocks containing tasks of this department
  if (deptFilter) {
    blocks = blocks.filter(b => b.departments.some(d => d.includes(deptFilter) || deptFilter.includes(d)));
  }

  sections.forEach(sec => {
    const row = document.createElement('div');
    row.className = 'section-row';

    // Section title
    const labelCol = document.createElement('div');
    labelCol.className = 'section-label-col';
    labelCol.innerHTML = `
      <div class="section-code">${sec.code}</div>
      <div class="section-detail">${sec.distance_km} km • ${sec.tracks} tracks • Max ${sec.max_speed_kmh} km/h</div>
    `;
    row.appendChild(labelCol);

    // Track lane
    const lane = document.createElement('div');
    lane.className = 'section-track-lane';

    // Night Shadow Band (01:00 to 05:30)
    const nightShadow = document.createElement('div');
    nightShadow.className = 'night-shadow-band';
    nightShadow.style.left = `${(60 / totalMinutes) * 100}%`;
    nightShadow.style.width = `${(270 / totalMinutes) * 100}%`;
    nightShadow.title = 'Night Shadow Low-Density Window (01:00 - 05:30)';
    lane.appendChild(nightShadow);

    // Afternoon Operational Window (12:00 to 14:00)
    const aftShadow = document.createElement('div');
    aftShadow.className = 'night-shadow-band';
    aftShadow.style.left = `${(720 / totalMinutes) * 100}%`;
    aftShadow.style.width = `${(120 / totalMinutes) * 100}%`;
    aftShadow.title = 'Afternoon Operational Window (12:00 - 14:00)';
    lane.appendChild(aftShadow);

    // 3. Render Train Transits
    trains.forEach(tr => {
      const trans = tr.transits.find(t => t.section_id === sec.id);
      if (!trans) return;

      const leftPct = (trans.entry_minute / totalMinutes) * 100;
      const widthPct = Math.max(1.2, ((trans.exit_minute - trans.entry_minute) / totalMinutes) * 100);

      const trainStrip = document.createElement('div');
      trainStrip.className = 'train-strip';
      trainStrip.style.left = `${leftPct}%`;
      trainStrip.style.width = `${widthPct}%`;

      if (tr.category === 'Vande Bharat') {
        trainStrip.classList.add('train-vb');
        trainStrip.style.top = '4px';
      } else if (tr.category === 'Rajdhani Express') {
        trainStrip.classList.add('train-raj');
        trainStrip.style.top = '6px';
      } else if (tr.category === 'Shatabdi Express') {
        trainStrip.classList.add('train-shat');
        trainStrip.style.top = '4px';
      } else if (tr.category === 'Mail / Express') {
        trainStrip.classList.add('train-mail');
        trainStrip.style.top = '8px';
      } else {
        trainStrip.classList.add('train-freight');
        trainStrip.style.top = '8px';
      }

      trainStrip.innerText = `🚆 ${tr.train_number} ${tr.name.split(' ')[0]}`;
      trainStrip.title = `${tr.name} (#${tr.train_number}) [${tr.category}]\nTransit: ${formatMin(trans.entry_minute)} - ${formatMin(trans.exit_minute)}\nPriority Rank: ${tr.priority_rank}`;
      lane.appendChild(trainStrip);
    });

    // 4. Render Scheduled Maintenance Blocks
    const secBlocks = blocks.filter(b => b.section_id === sec.id);
    secBlocks.forEach(blk => {
      const leftPct = (blk.start_minute / totalMinutes) * 100;
      const widthPct = Math.max(2.0, ((blk.end_minute - blk.start_minute) / totalMinutes) * 100);

      const blockStrip = document.createElement('div');
      blockStrip.className = `block-strip ${blk.is_joint_block ? 'is-joint' : ''} ${blk.departments.some(d => d.includes('Emergency')) ? 'is-emergency' : ''}`;
      blockStrip.style.left = `${leftPct}%`;
      blockStrip.style.width = `${widthPct}%`;

      // Department-coded border and background in light theme
      let deptBorder = '#0284C7';
      let deptBg = '#E0F2FE';
      if (blk.is_joint_block) {
        deptBorder = '#10B981';
        deptBg = '#D1FAE5';
      } else if (blk.departments.some(d => d.includes('Emergency'))) {
        deptBorder = '#EF4444';
        deptBg = '#FEE2E2';
      } else if (blk.departments.some(d => d.includes('Signalling'))) {
        deptBorder = '#F59E0B';
        deptBg = '#FEF3C7';
      } else if (blk.departments.some(d => d.includes('Traction'))) {
        deptBorder = '#8B5CF6';
        deptBg = '#EDE9FE';
      }

      blockStrip.style.borderColor = deptBorder;
      blockStrip.style.backgroundColor = deptBg;

      const primaryTaskId = blk.tasks[0];
      const primaryTask = tasks.find(t => t.id === primaryTaskId);

      const jointBadge = blk.is_joint_block ? `<span class="badge badge-success" style="font-size:8px; padding:1px 4px;">⚡ JOINT</span>` : '';
      const powerBadge = blk.power_block_active ? `<span class="badge badge-warning" style="font-size:8px; padding:1px 4px;">25kV OFF</span>` : '';

      blockStrip.innerHTML = `
        <div class="block-header-mini">
          <span style="color:${deptBorder}; font-weight:700;">${blk.block_id} (${blk.duration_hours}h)</span>
          <div style="display:flex; gap:3px;">${jointBadge}${powerBadge}</div>
        </div>
        <div class="block-title-mini">${blk.tasks.join(', ')} • ${primaryTask ? primaryTask.title : ''}</div>
      `;

      blockStrip.onclick = () => {
        if (primaryTaskId) openExplainDrawer(primaryTaskId);
      };

      lane.appendChild(blockStrip);
    });

    row.appendChild(lane);
    grid.appendChild(row);
  });

  if (window.lucide) window.lucide.createIcons();
}

function formatMin(mins) {
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return `${h.toString().padStart(2, '0')}:${m.toString().padStart(2, '0')}`;
}
