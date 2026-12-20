from collections import defaultdict, deque
from typing import Optional

from sqlalchemy.orm import Session

from backend.models import Task, TaskDependency, TaskExecution
from backend.services.embedding_service import cosine_similarity, embed_text


def would_create_cycle(
    db: Session,
    task_id: int,
    depends_on_task_id: int,
) -> bool:
    """
    Edge is: task_id depends on depends_on_task_id.
    Adding this edge creates a cycle iff task_id is already reachable by
    following dependencies starting from depends_on_task_id.
    """
    if task_id == depends_on_task_id:
        return True

    visited: set[int] = set()
    stack = [depends_on_task_id]

    while stack:
        current = stack.pop()
        if current == task_id:
            return True
        if current in visited:
            continue
        visited.add(current)
        rows = (
            db.query(TaskDependency.depends_on_task_id)
            .filter(TaskDependency.task_id == current)
            .all()
        )
        for (nxt,) in rows:
            if nxt not in visited:
                stack.append(nxt)

    return False


def add_dependency(
    db: Session,
    task_id: int,
    depends_on_task_id: int,
    reason: Optional[str] = None,
) -> TaskDependency:
    if task_id == depends_on_task_id:
        raise ValueError("A task cannot depend on itself.")

    task = db.query(Task).filter(Task.id == task_id).first()
    blocker = db.query(Task).filter(Task.id == depends_on_task_id).first()
    if not task or not blocker:
        raise LookupError("Task or dependency task not found.")

    if task.project_id != blocker.project_id:
        raise ValueError("Dependencies can only connect tasks within the same project.")

    existing = (
        db.query(TaskDependency)
        .filter(
            TaskDependency.task_id == task_id,
            TaskDependency.depends_on_task_id == depends_on_task_id,
        )
        .first()
    )
    if existing:
        return existing

    if would_create_cycle(db, task_id, depends_on_task_id):
        raise ValueError(
            f"Adding dependency (#{task_id} depends on #{depends_on_task_id}) would create a cycle."
        )

    edge = TaskDependency(
        task_id=task_id,
        depends_on_task_id=depends_on_task_id,
        reason=(reason or "").strip() or None,
    )
    db.add(edge)
    db.commit()
    db.refresh(edge)
    return edge


def topological_sort_tasks(
    task_ids: list[int],
    edges: list[tuple[int, int]],
) -> tuple[list[int], bool, list[int]]:
    """
    Kahn's algorithm.
    Each edge is `(task_id, depends_on_task_id)` meaning `depends_on_task_id` must execute BEFORE `task_id`.
    Returns `(execution_order, has_cycle, cycle_nodes)`.
    """
    id_set = set(task_ids)
    in_degree: dict[int, int] = {tid: 0 for tid in task_ids}
    adj: dict[int, list[int]] = defaultdict(list)

    for task_id, blocker_id in edges:
        if task_id in id_set and blocker_id in id_set and task_id != blocker_id:
            adj[blocker_id].append(task_id)
            in_degree[task_id] += 1

    queue = deque(sorted(tid for tid, deg in in_degree.items() if deg == 0))
    order: list[int] = []

    while queue:
        node = queue.popleft()
        order.append(node)
        for nxt in sorted(adj[node]):
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                queue.append(nxt)

    has_cycle = len(order) != len(task_ids)
    cycle_nodes = sorted(tid for tid in task_ids if tid not in set(order)) if has_cycle else []
    return order, has_cycle, cycle_nodes


def resolve_extracted_dependencies(
    db: Session,
    meeting_tasks_with_refs: list[tuple[Task, list[str]]],
    project_id: Optional[int],
) -> int:
    """
    Match LLM-extracted `depends_on_titles` against tasks in the same meeting/project
    using exact match, substring fallback, and embedding similarity (>= 0.78).
    """
    if not project_id or not meeting_tasks_with_refs:
        return 0

    candidates = (
        db.query(Task)
        .filter(Task.project_id == project_id)
        .all()
    )
    if len(candidates) < 2:
        return 0

    created_count = 0
    for task, dep_titles in meeting_tasks_with_refs:
        for raw_ref in dep_titles or []:
            ref = (raw_ref or "").strip()
            if not ref:
                continue
            ref_lower = ref.lower()

            matched: Optional[Task] = None

            # 1. Exact case-insensitive match
            for c in candidates:
                if c.id == task.id:
                    continue
                if c.title.strip().lower() == ref_lower:
                    matched = c
                    break

            # 2. Substring match
            if not matched:
                for c in candidates:
                    if c.id == task.id:
                        continue
                    c_lower = c.title.strip().lower()
                    if len(ref_lower) >= 5 and (ref_lower in c_lower or c_lower in ref_lower):
                        matched = c
                        break

            # 3. Semantic similarity fallback
            if not matched:
                try:
                    ref_vec = embed_text(ref)
                    best_sim = 0.0
                    best_task = None
                    for c in candidates:
                        if c.id == task.id or not c.embedding_json:
                            continue
                        sim = cosine_similarity(ref_vec, c.embedding_json)
                        if sim > best_sim:
                            best_sim = sim
                            best_task = c
                    if best_task and best_sim >= 0.78:
                        matched = best_task
                except Exception:
                    matched = None

            if not matched:
                continue

            try:
                existing = (
                    db.query(TaskDependency)
                    .filter(
                        TaskDependency.task_id == task.id,
                        TaskDependency.depends_on_task_id == matched.id,
                    )
                    .first()
                )
                if not existing and not would_create_cycle(db, task.id, matched.id):
                    db.add(
                        TaskDependency(
                            task_id=task.id,
                            depends_on_task_id=matched.id,
                            reason=f"Extracted from transcript: '{ref}'",
                        )
                    )
                    db.flush()
                    created_count += 1
            except Exception:
                continue

    return created_count


def get_task_dependency_info(db: Session, task_id: int) -> dict:
    blocked_by_rows = (
        db.query(TaskDependency, Task)
        .join(Task, Task.id == TaskDependency.depends_on_task_id)
        .filter(TaskDependency.task_id == task_id)
        .all()
    )
    blocks_rows = (
        db.query(TaskDependency, Task)
        .join(Task, Task.id == TaskDependency.task_id)
        .filter(TaskDependency.depends_on_task_id == task_id)
        .all()
    )
    return {
        "blocked_by": [
            {
                "task_id": blocker.id,
                "title": blocker.title,
                "status": blocker.status,
                "reason": edge.reason,
            }
            for edge, blocker in blocked_by_rows
        ],
        "blocks": [
            {
                "task_id": dep.id,
                "title": dep.title,
                "status": dep.status,
                "reason": edge.reason,
            }
            for edge, dep in blocks_rows
        ],
    }


def build_project_dependency_graph(db: Session, project_id: int) -> dict:
    tasks = (
        db.query(Task)
        .filter(Task.project_id == project_id)
        .order_by(Task.id.asc())
        .all()
    )
    task_map = {t.id: t for t in tasks}
    task_ids = list(task_map.keys())

    if not task_ids:
        return {
            "project_id": project_id,
            "nodes": [],
            "edges": [],
            "execution_order": [],
            "has_cycle": False,
            "cycle_nodes": [],
        }

    edge_rows = (
        db.query(TaskDependency)
        .filter(
            TaskDependency.task_id.in_(task_ids),
            TaskDependency.depends_on_task_id.in_(task_ids),
        )
        .all()
    )

    # Track synced executions to show whether blocker issues already exist externally
    exec_rows = (
        db.query(TaskExecution)
        .filter(
            TaskExecution.task_id.in_(task_ids),
            TaskExecution.status == "succeeded",
        )
        .all()
    )
    synced_by_task: dict[int, list[dict]] = defaultdict(list)
    for ex in exec_rows:
        synced_by_task[ex.task_id].append(
            {
                "provider": ex.provider,
                "external_issue_key": ex.external_issue_key,
                "external_issue_url": ex.external_issue_url,
                "is_mock": bool(ex.is_mock),
            }
        )

    edge_pairs = [(e.task_id, e.depends_on_task_id) for e in edge_rows]
    execution_order, has_cycle, cycle_nodes = topological_sort_tasks(task_ids, edge_pairs)

    blockers_map: dict[int, list[int]] = defaultdict(list)
    for tid, bid in edge_pairs:
        blockers_map[tid].append(bid)

    # Compute depth layer (0 = no blockers, 1 = depends on layer 0, ...)
    layers: dict[int, int] = {}
    for tid in execution_order:
        if not blockers_map[tid]:
            layers[tid] = 0
        else:
            layers[tid] = max(layers.get(bid, 0) for bid in blockers_map[tid]) + 1

    nodes = []
    for tid in execution_order + [i for i in task_ids if i not in set(execution_order)]:
        t = task_map[tid]
        blocker_ids = blockers_map[tid]
        unmet = [
            bid
            for bid in blocker_ids
            if task_map[bid].status != "completed" and not synced_by_task.get(bid)
        ]
        if synced_by_task.get(tid):
            readiness = "synced"
        elif t.status == "completed":
            readiness = "completed"
        elif t.status == "rejected":
            readiness = "rejected"
        elif unmet:
            readiness = "blocked"
        else:
            readiness = "ready"

        nodes.append(
            {
                "task_id": t.id,
                "meeting_id": t.meeting_id,
                "title": t.title,
                "status": t.status,
                "assignee": t.assignee,
                "readiness": readiness,
                "layer": layers.get(tid, 0),
                "blocker_ids": blocker_ids,
                "unmet_blocker_ids": unmet,
                "synced": synced_by_task.get(tid, []),
            }
        )

    edges = [
        {
            "id": e.id,
            "task_id": e.task_id,
            "depends_on_task_id": e.depends_on_task_id,
            "reason": e.reason,
        }
        for e in edge_rows
    ]

    return {
        "project_id": project_id,
        "nodes": nodes,
        "edges": edges,
        "execution_order": execution_order,
        "has_cycle": has_cycle,
        "cycle_nodes": cycle_nodes,
    }
