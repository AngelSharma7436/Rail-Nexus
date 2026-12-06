"""
Rail Nexus - Baseline (Conventional) Scheduler
Simulates the current uncoordinated departmental scheduling practice:
- Each department requests blocks independently based on local preference
- No cross-department joint-maintenance co-location
- No automated constraint checking against high-density train timetables
Calculates real mathematical baseline metrics for direct benchmarking.
"""

from typing import List, Dict, Tuple, Any
from models import (
    MaintenanceTask,
    Train,
    ScheduledBlock,
    BenchmarkMetrics,
    TaskStatus,
)


def run_baseline_schedule(
    tasks: List[MaintenanceTask],
    trains: List[Train],
    safety_buffer_minutes: int = 20,
) -> Tuple[List[ScheduledBlock], BenchmarkMetrics, List[Dict[str, Any]]]:
    """
    Simulates conventional scheduling:
    Uses preferred_start_minute of each task as requested by individual departments.
    Evaluates real train conflicts, separate block hours, and operational disruptions.
    """
    blocks: List[ScheduledBlock] = []
    conflicts: List[Dict[str, Any]] = []
    conflict_count = 0
    total_block_minutes = 0
    passenger_delay_minutes = 0

    scheduled_tasks_count = 0

    for task in tasks:
        # Default start if not specified: spread through morning/afternoon
        start = task.preferred_start_minute if task.preferred_start_minute is not None else 480
        duration_mins = int(task.duration_hours * 60)
        end = min(1440, start + duration_mins)

        total_block_minutes += duration_mins

        # Check for conflicts with trains on the same section
        task_has_conflict = False
        for train in trains:
            for transit in train.transits:
                if transit.section_id == task.section_id:
                    # Overlap with train window + safety buffer
                    train_start = max(0, transit.entry_minute - safety_buffer_minutes)
                    train_end = min(1440, transit.exit_minute + safety_buffer_minutes)

                    if not (end <= train_start or start >= train_end):
                        # Collision!
                        task_has_conflict = True
                        conflict_count += 1
                        
                        # Calculate passenger delay penalty
                        overlap_duration = min(end, train_end) - max(start, train_start)
                        if train.priority_rank == 1:
                            delay = overlap_duration + 30  # High priority trains suffer speed deceleration & queuing
                        elif train.priority_rank == 2:
                            delay = overlap_duration + 20
                        else:
                            delay = overlap_duration + 10
                        passenger_delay_minutes += delay

                        conflicts.append({
                            "task_id": task.id,
                            "task_title": task.title,
                            "department": task.department.value,
                            "section_id": task.section_id,
                            "train_number": train.train_number,
                            "train_name": train.name,
                            "train_priority": train.priority_rank,
                            "train_window": f"{transit.entry_minute // 60:02d}:{transit.entry_minute % 60:02d} - {transit.exit_minute // 60:02d}:{transit.exit_minute % 60:02d}",
                            "block_window": f"{start // 60:02d}:{start % 60:02d} - {end // 60:02d}:{end % 60:02d}",
                            "estimated_delay_mins": delay,
                        })

        # In conventional baseline, each task gets its own block (no joint maintenance)
        block = ScheduledBlock(
            block_id=f"BASE-BLK-{task.id}",
            section_id=task.section_id,
            start_minute=start,
            end_minute=end,
            start_time_str=f"{start // 60:02d}:{start % 60:02d}",
            end_time_str=f"{end // 60:02d}:{end % 60:02d}",
            duration_hours=round(duration_mins / 60, 2),
            tasks=[task.id],
            departments=[task.department.value],
            is_joint_block=False,
            power_block_active=task.power_block_required,
            traffic_block_active=task.traffic_block_required,
            color="#ff5555" if task_has_conflict else "#4a90e2",
        )
        blocks.append(block)
        if not task_has_conflict:
            scheduled_tasks_count += 1

    total_tasks = len(tasks)
    total_block_hours = round(total_block_minutes / 60, 2)
    # Efficiency is reduced severely by conflicts and fragmented windows
    efficiency = max(20.0, round(100.0 - (conflict_count * 15.0) - (total_block_hours * 1.5), 1))

    metrics = BenchmarkMetrics(
        total_tasks=total_tasks,
        tasks_completed=scheduled_tasks_count,
        completion_rate_percent=round((scheduled_tasks_count / max(1, total_tasks)) * 100, 1),
        total_blocks_created=len(blocks),
        total_block_hours=total_block_hours,
        train_conflicts=conflict_count,
        joint_blocks_count=0,
        joint_hours_saved=0.0,
        estimated_passenger_delay_minutes=passenger_delay_minutes,
        track_utilization_efficiency=efficiency,
    )

    return blocks, metrics, conflicts
