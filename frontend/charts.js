/**
 * Rail Nexus - Chart.js Visualizations (Light SaaS Palette)
 * Benchmarking Conventional Baseline vs Rail Nexus CP-SAT.
 */

let barChartInstance = null;
let radarChartInstance = null;

function initBenchmarkCharts(comparisonData) {
  if (!comparisonData) return;

  const baseline = comparisonData.baseline;
  const opt = comparisonData.optimized;

  // 1. Grouped Bar Chart
  const barCtx = document.getElementById('benchmarkBarChart');
  if (barCtx) {
    if (barChartInstance) barChartInstance.destroy();

    barChartInstance = new Chart(barCtx, {
      type: 'bar',
      data: {
        labels: ['Train Conflicts', 'Block Hours (hrs)', 'Delay Penalty (hrs)', 'Joint Blocks', 'Efficiency (%)'],
        datasets: [
          {
            label: 'Conventional (Manual)',
            data: [
              baseline.train_conflicts,
              baseline.total_block_hours,
              (baseline.estimated_passenger_delay_minutes / 60).toFixed(1),
              baseline.joint_blocks_count,
              baseline.track_utilization_efficiency,
            ],
            backgroundColor: '#F43F5E', // Rose/Red
            borderRadius: 6,
          },
          {
            label: 'Rail Nexus (CP-SAT)',
            data: [
              opt.train_conflicts,
              opt.total_block_hours,
              (opt.estimated_passenger_delay_minutes / 60).toFixed(1),
              opt.joint_blocks_count,
              opt.track_utilization_efficiency,
            ],
            backgroundColor: '#0284C7', // Sky Blue
            borderRadius: 6,
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            position: 'top',
            labels: {
              color: '#334155',
              font: { family: 'Inter', size: 12, weight: '500' }
            }
          },
          tooltip: {
            backgroundColor: '#FFFFFF',
            titleColor: '#0F172A',
            bodyColor: '#334155',
            borderColor: '#E2E8F0',
            borderWidth: 1,
            boxPadding: 4,
          }
        },
        scales: {
          x: {
            grid: { display: false },
            ticks: { color: '#64748B', font: { family: 'Inter', size: 11 } }
          },
          y: {
            grid: { color: '#F1F5F9' },
            ticks: { color: '#64748B', font: { family: 'Inter', size: 11 } }
          }
        }
      }
    });
  }

  // 2. Radar Operational Profile Chart
  const radarCtx = document.getElementById('benchmarkRadarChart');
  if (radarCtx) {
    if (radarChartInstance) radarChartInstance.destroy();

    radarChartInstance = new Chart(radarCtx, {
      type: 'radar',
      data: {
        labels: [
          'Safety Buffer Compliance',
          'Corridor Throughput',
          'Joint Department Synergy',
          'Passenger Punctuality',
          'Dynamic Resilience'
        ],
        datasets: [
          {
            label: 'Conventional (Manual)',
            data: [40, 50, 10, 45, 30],
            backgroundColor: 'rgba(244, 63, 94, 0.15)',
            borderColor: '#F43F5E',
            pointBackgroundColor: '#F43F5E',
            borderWidth: 2,
          },
          {
            label: 'Rail Nexus (CP-SAT)',
            data: [100, 95, 92, 100, 95],
            backgroundColor: 'rgba(2, 132, 199, 0.18)',
            borderColor: '#0284C7',
            pointBackgroundColor: '#0284C7',
            borderWidth: 2,
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            position: 'top',
            labels: {
              color: '#334155',
              font: { family: 'Inter', size: 12, weight: '500' }
            }
          }
        },
        scales: {
          r: {
            angleLines: { color: '#E2E8F0' },
            grid: { color: '#F1F5F9' },
            pointLabels: {
              color: '#475569',
              font: { family: 'Inter', size: 11 }
            },
            ticks: {
              display: false,
              max: 100,
              min: 0,
            }
          }
        }
      }
    });
  }
}
