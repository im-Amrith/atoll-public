"""Tells open pages that something changed, and nothing more. The page then asks with its own rights."""

import threading
from collections.abc import Callable, Iterable


class Live:
    def __init__(self):
        self._lock = threading.Lock()
        self._listeners: dict[int, tuple[str, str, Callable[[str], None]]] = {}
        self._next = 0
        self.also: Callable[[str], None] | None = None  # the demo's made-up teammates hear of every change

    def listen(self, team_id: str, person_id: str, send: Callable[[str], None]) -> Callable[[], None]:
        with self._lock:
            self._next += 1
            number = self._next
            self._listeners[number] = (team_id, person_id, send)

        def stop() -> None:
            with self._lock:
                self._listeners.pop(number, None)
        return stop

    def tell(self, team_id: str, audience: Iterable[str | None]) -> None:
        """audience holds person IDs. None in it means the whole team."""
        people = set(audience)
        with self._lock:
            listeners = list(self._listeners.values())
        sends = [send for team, person, send in listeners if team == team_id and (None in people or person in people)]
        for send in sends:
            send("changed")
        if self.also:
            self.also(team_id)
