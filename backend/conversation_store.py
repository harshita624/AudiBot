from collections import deque
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Turn:
    role: str
    text: str
    intent: Optional[str] = None
    resolved_location: Optional[str] = None


@dataclass
class Session:
    turns: deque = field(default_factory=lambda: deque(maxlen=8))
    nav_last_location: Optional[str] = None
    weather_last_location: Optional[str] = None
    # FIX: Store pending destination when bot finds a place and awaits "yes/navigate"
    pending_destination: Optional[str] = None

    @property
    def last_location(self) -> Optional[str]:
        return self.nav_last_location

    @last_location.setter
    def last_location(self, value: Optional[str]):
        self.nav_last_location = value

    def add_turn(self, role: str, text: str,
                 intent: Optional[str] = None,
                 location: Optional[str] = None):
        self.turns.append(Turn(role=role, text=text,
                               intent=intent, resolved_location=location))
        if location and location.lower().strip() not in {"there", "here", "it"}:
            if intent in ("GET_ROUTE", "GET_TRAFFIC",
                          "GET_ALTERNATE_ROUTE", "GET_ETA", "GET_DISTANCE",
                          "FIND_NEARBY"):
                self.nav_last_location = location
            elif intent == "GET_WEATHER":
                self.weather_last_location = location

    def get_history_text(self) -> str:
        lines = []
        for turn in self.turns:
            prefix = "User" if turn.role == "user" else "Assistant"
            lines.append(f"{prefix}: {turn.text}")
        return "\n".join(lines)

    def is_affirmative(self, text: str) -> bool:
        """Check if user is saying yes to a pending action."""
        t = text.lower().strip().rstrip("!?.")
        return t in {"yes", "yeah", "yep", "yup", "sure", "ok", "okay",
                     "alright", "go", "navigate", "navigate there",
                     "navigate me there", "yes navigate me there",
                     "take me there", "yes please", "please"}


_sessions: dict[str, "Session"] = {}


def _make_key(session_id: str, user_id: Optional[str] = None) -> str:
    return f"{user_id}:{session_id}" if user_id else session_id


def get_session(session_id: str, user_id: Optional[str] = None) -> Session:
    key = _make_key(session_id, user_id)
    if key not in _sessions:
        _sessions[key] = Session()
    return _sessions[key]


def clear_session(session_id: str, user_id: Optional[str] = None):
    key = _make_key(session_id, user_id)
    _sessions.pop(key, None)