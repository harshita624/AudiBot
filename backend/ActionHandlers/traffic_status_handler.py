# ActionHandlers/traffic_status_handler.py
import sys, os
from typing import Optional  # FIXED: moved to top
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for p in [_HERE, _ROOT]:
    if p not in sys.path:
        sys.path.insert(0, p)

import FetchServices.fetch_maps as fetch_maps
from config import EVERYDAYLOCATIONS
import driver_rag, conversation_store
from conversation_store import Session
from datetime import datetime, timedelta
import logging

logger = logging.getLogger(__name__)


def _resolve_destination(routeInfo: dict, state: Session,
                         user_id: Optional[str] = None) -> Optional[str]:
    entities    = routeInfo.get("entities", {})
    is_dep      = routeInfo.get("is_dependent", False)
    destination = entities.get("destination")
    if not destination and is_dep:
        destination = state.nav_last_location
    if not destination or not destination.strip():
        return None
    destination = destination.strip()
    if destination.lower() in EVERYDAYLOCATIONS:
        try:
            rag = driver_rag.retrieve_memory(f"{destination} address", user_id=user_id)
            if rag and rag.strip() and "don't know" not in rag.lower():
                return rag.strip()
        except Exception as e:
            logger.error(f"RAG failed for '{destination}': {e}")
    return destination


def _get_origin(user_location: dict) -> Optional[str]:
    lat = user_location.get("latitude")
    lon = user_location.get("longitude")
    return f"{lat},{lon}" if lat is not None and lon is not None else None


def _traffic_reply(destination: str, data: dict) -> str:
    cong  = data.get("congestion", "CLEAR")
    delay = data.get("delay_minutes", 0)
    dur   = data.get("duration_text", "")
    if cong == "CLEAR":
        return f"Traffic to {destination} is clear. You should reach in about {dur} with no delays."
    elif cong == "MODERATE":
        return f"Moderate traffic to {destination}. Expect around {delay} min delay — about {dur} total."
    else:
        return (f"Heavy traffic to {destination} — {delay} min delay. "
                f"About {dur} total. Ask me for an alternate route.")


def _eta_reply(destination: str, data: dict) -> str:
    dur_sec = data.get("duration_seconds", 0)
    dur     = data.get("duration_text", "unknown")
    cong    = data.get("congestion", "CLEAR").lower()
    if dur_sec:
        eta = (datetime.now().replace(second=0, microsecond=0)
               + timedelta(seconds=dur_sec))
        eta_str = eta.strftime("%I:%M %p").lstrip("0")
        return (f"You'll reach {destination} at around {eta_str} — "
                f"about {dur} from now. Traffic is {cong}.")
    return f"It will take about {dur} to reach {destination}. Traffic is {cong}."


def _distance_reply(destination: str, data: dict) -> str:
    dist = data.get("distance_text", "unknown")
    dur  = data.get("duration_text", "unknown")
    return f"{destination} is {dist} away — about {dur} by road without traffic."


def traffic_status_action(routeInfo: dict, text: str,
                          session_id: str, user_id: Optional[str] = None) -> dict:
    state         = conversation_store.get_session(session_id=session_id, user_id=user_id)
    intent        = routeInfo.get("intent", "GET_TRAFFIC")
    user_location = routeInfo.get("user_location", {})

    origin = _get_origin(user_location)
    if not origin:
        return {"reply": "I need your GPS location to check traffic. Please enable location services.",
                "action": "CLARIFY", "data": {"missing": "origin"}}

    destination = _resolve_destination(routeInfo, state, user_id)
    if not destination:
        return {"reply": "Which destination would you like traffic info for?",
                "action": "CLARIFY", "data": {"missing": "destination"}}

    logger.info(f"traffic_status_action: intent={intent} dest={destination!r}")

    try:
        if intent == "GET_DISTANCE":
            data  = fetch_maps.get_distance_duration(origin=origin, destination=destination)
            if "error" in data:
                raise RuntimeError(data["error"])
            reply = _distance_reply(destination, data)
            out   = {"distance_text": data.get("distance_text"),
                     "duration_text": data.get("duration_text"),
                     "destination": destination, "origin": origin}
        else:
            data = fetch_maps.get_route_data(origin=origin, destination=destination, traffic=True)
            if "error" in data:
                raise RuntimeError(data["error"])
            primary = data.get("primary_route", {})
            reply   = _eta_reply(destination, primary) if intent == "GET_ETA" \
                      else _traffic_reply(destination, primary)
            out     = {"congestion":    primary.get("congestion"),
                       "delay_minutes": primary.get("delay_minutes"),
                       "duration_text": primary.get("duration_text"),
                       "destination":   destination, "origin": origin}

        state.nav_last_location = destination
        return {"reply": reply, "action": "REPLY", "data": out}

    except Exception as e:
        logger.error(f"traffic_status_action error: {e}")
        return {"reply": f"I couldn't get traffic info for {destination} right now.",
                "action": "ERROR", "data": {"error": str(e)}}