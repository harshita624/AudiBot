# ActionHandlers/navigation_handler.py
import sys, os, re
from typing import Optional
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for p in [_HERE, _ROOT]:
    if p not in sys.path:
        sys.path.insert(0, p)

import FetchServices.fetch_maps as fetch_maps
import conversation_store
from conversation_store import Session
from config import EVERYDAYLOCATIONS
import driver_rag
import logging

logger = logging.getLogger(__name__)

# FIX: Category words (hospital, cafe, airport) should go to Maps nearest-search
# NOT to EVERYDAYLOCATIONS RAG lookup which asks to "save your hospital address"
_CATEGORY_WORDS = {
    "hospital","clinic","airport","bus stand","bus station","railway station",
    "train station","metro station","petrol pump","petrol station","fuel station",
    "gas station","pharmacy","chemist","police station","fire station","atm",
    "bank","school","college","restaurant","hotel","cafe","coffee shop","mall",
    "market","temple","church","mosque","park","stadium","museum"
}


def _clean_step(instruction: str) -> str:
    instruction = instruction.replace("&amp;", "&").replace("&lt;","<").replace("&gt;",">")
    instruction = re.sub(r'[âã€]+', '→', instruction)
    return instruction.strip()


def _resolve_destination(routeInfo: dict, state: Session, user_id=None):
    entities    = routeInfo.get("entities", {})
    is_dep      = routeInfo.get("is_dependent", False)
    destination = entities.get("destination")

    if not destination and is_dep:
        destination = state.nav_last_location
    if not destination or not destination.strip():
        return None, False

    destination = destination.strip()

    # FIX: Category words go directly to Maps — don't treat them as RAG labels
    if destination.lower() in _CATEGORY_WORDS:
        return destination, False

    # Everyday labels (home/office/gym) → RAG lookup
    if destination.lower() in EVERYDAYLOCATIONS:
        try:
            rag = driver_rag.retrieve_memory(f"{destination} address", user_id=user_id)
            if rag and rag.strip() and "don't know" not in rag.lower():
                return rag.strip(), False
        except Exception as e:
            logger.error(f"RAG failed for '{destination}': {e}")
        return None, True   # label found but no address saved

    return destination, False


def _get_origin(user_location: dict) -> Optional[str]:
    lat = user_location.get("latitude")
    lon = user_location.get("longitude")
    return f"{lat},{lon}" if lat is not None and lon is not None else None


def _format_route(destination: str, primary: dict, steps: list) -> str:
    via        = primary.get("summary", "the main road")
    distance   = primary.get("distance_text", "")
    duration   = primary.get("duration_text", "")
    congestion = primary.get("congestion", "CLEAR")
    delay      = primary.get("delay_minutes", 0)

    if congestion == "CLEAR":
        traffic = "Traffic is clear."
    elif congestion == "MODERATE":
        traffic = f"Moderate traffic — about {delay} min delay."
    else:
        traffic = f"Heavy traffic — {delay} min delay. Ask me for an alternate route."

    summary = f"Heading to {destination} via {via}. {distance}, about {duration}. {traffic}"
    if not steps:
        return summary
    shown      = steps[:5]
    step_lines = "\n".join(f"{i+1}. {_clean_step(s['instruction'])} — {s['distance']}"
                           for i, s in enumerate(shown))
    more = f"\n…and {len(steps)-5} more steps." if len(steps) > 5 else ""
    return f"{summary}\n\nTurn-by-turn:\n{step_lines}{more}"


def _format_alternates(destination: str, alternates: list) -> str:
    if not alternates:
        return (f"Google Maps only found one route to {destination}. "
                "No alternates available — the route may be too short.")
    labels = ["Fastest alternate", "Shorter route", "Another option"]
    lines  = [f"Here are {len(alternates)} alternate route(s) to {destination}:"]
    for i, r in enumerate(alternates):
        delay = r.get("delay_minutes", 0)
        cong  = r.get("congestion", "CLEAR").capitalize()
        dt    = f", {delay} min delay" if delay > 0 else ", no delay"
        lbl   = labels[i] if i < len(labels) else f"Option {i+1}"
        lines.append(f"{i+1}. {lbl} — via {r.get('summary','alternate road')}: "
                     f"{r.get('distance_text','')}, {r.get('duration_text','')}{dt}. "
                     f"Traffic: {cong}.")
    return "\n".join(lines)


def navigation_action(routeInfo: dict, session_id: str,
                      user_id: Optional[str] = None) -> dict:
    state         = conversation_store.get_session(session_id=session_id, user_id=user_id)
    intent        = routeInfo.get("intent", "GET_ROUTE")
    user_location = routeInfo.get("user_location", {})

    origin = _get_origin(user_location)
    if not origin:
        return {"reply": "I need your GPS location to give directions. "
                         "Please enable location services.",
                "action": "CLARIFY", "data": {"missing": "origin"}}

    destination, label_unresolved = _resolve_destination(routeInfo, state, user_id)

    if label_unresolved:
        raw = (routeInfo.get("entities", {}).get("destination") or "home").lower()
        return {"reply": f"I don't have your {raw} address saved. "
                         f"Say 'save my {raw} as <address>' first.",
                "action": "CLARIFY", "data": {"missing": "saved_address", "label": raw}}

    if not destination:
        return {"reply": "Where would you like to go?",
                "action": "CLARIFY", "data": {"missing": "destination"}}

    logger.info(f"navigation_action: intent={intent} origin={origin!r} dest={destination!r}")

    try:
        data = fetch_maps.get_route_data(origin=origin, destination=destination, traffic=True)
        if "error" in data:
            raise RuntimeError(data["error"])

        if intent == "GET_ALTERNATE_ROUTE":
            reply = _format_alternates(destination, data.get("alternative_routes", []))
            out   = {"alternative_routes": data.get("alternative_routes",[]),
                     "destination": destination, "origin": origin}
        else:
            steps = data.get("steps", [])
            if not steps:
                try:
                    steps = fetch_maps.get_route_steps(origin=origin, destination=destination)
                except Exception:
                    steps = []
            reply = _format_route(destination, data.get("primary_route", {}), steps)
            out   = {**data, "destination": destination, "origin": origin}

        state.nav_last_location = destination
        return {"reply": reply, "action": "NAVIGATION", "data": out}

    except Exception as e:
        logger.error(f"navigation_action error: {e}")
        return {"reply": "I'm having trouble connecting to maps right now.",
                "action": "ERROR", "data": {"error": str(e)}}