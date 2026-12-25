import asyncio
import json
from typing import Any, Dict, Optional, Tuple

MAX_SSE_LISTENERS = 500


class EventBroadcaster:
    def __init__(self):
        # Maps queue -> (normalized_role, linked_employee_id)
        self._listeners: Dict[asyncio.Queue, Tuple[str, Optional[str]]] = {}

    async def subscribe(
        self,
        role: str = "SUPER_ADMIN",
        employee_id: Optional[str] = None,
    ) -> asyncio.Queue:
        # Enforce bounded total listeners to prevent memory exhaustion
        if len(self._listeners) >= MAX_SSE_LISTENERS:
            oldest_queue = next(iter(self._listeners))
            self._listeners.pop(oldest_queue, None)
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._listeners[queue] = ((role or "EMPLOYEE").strip().upper(), employee_id)
        return queue

    def unsubscribe(self, queue: asyncio.Queue):
        self._listeners.pop(queue, None)

    async def broadcast(self, event_type: str, data: Dict[str, Any]):
        if not self._listeners:
            return
        payload = json.dumps({"event": event_type, "data": data})
        target_emp_id = data.get("employee_id")
        for queue, (role, emp_id) in list(self._listeners.items()):
            # Employees only receive events scoped to their own employee_id
            if role == "EMPLOYEE":
                if not emp_id or not target_emp_id or emp_id != target_emp_id:
                    continue
            try:
                if queue.full():
                    try:
                        queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                queue.put_nowait(payload)
            except Exception:
                self.unsubscribe(queue)


broadcaster = EventBroadcaster()
