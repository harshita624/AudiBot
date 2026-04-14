# ActionHandlers/places_handler.py
# FIX: Sets nav_last_location + pending_destination so "yes/navigate there" works
import sys, os
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for p in [_HERE, _ROOT]:
    if p not in sys.path:
        sys.path.insert(0, p)

import FetchServices.fetch_maps as fetch_maps
import conversation_store
import logging
from typing import Optional

logger = logging.getLogger(__name__)

_DEFAULT_CATEGORIES = ["restaurant", "petrol pump", "atm", "pharmacy", "hospital"]


def _get_origin(user_location: dict) -> Optional[str]:
    lat = user_location.get("latitude")
    lon = user_location.get("longitude")
    return f"{lat},{lon}" if lat is not None and lon is not None else None


def places_action(routeInfo: dict, text: str,
                  session_id: str, user_id: Optional[str] = None) -> dict:
    user_location = routeInfo.get("user_location", {})
    entities      = routeInfo.get("entities", {})
    place_type    = (entities.get("destination") or "").strip().lower()

    state  = conversation_store.get_session(session_id, user_id=user_id)
    origin = _get_origin(user_location)

    if not origin:
        return {
            "reply":  "I need your GPS location to find nearby places. Please enable location services.",
            "action": "CLARIFY",
            "data":   {"missing": "origin"}
        }

    if not place_type:
        return {
            "reply":  "I can find nearby restaurants, petrol pumps, ATMs, pharmacies, hospitals, cafes, and more. What are you looking for?",
            "action": "REPLY",
            "data":   {"available_categories": _DEFAULT_CATEGORIES}
        }

    try:
        route = fetch_maps.get_route_data(origin=origin, destination=place_type, traffic=False)
        if "error" in route:
            return {
                "reply":  f"I couldn't find a {place_type} near you right now.",
                "action": "REPLY",
                "data":   {}
            }

        primary  = route.get("primary_route", {})
        # FIX: get the resolved real destination name from route data
        dest     = route.get("destination") or primary.get("destination") or place_type
        distance = primary.get("distance_text", "")
        duration = primary.get("duration_text", "")

        # FIX: Set both so followup "yes" and "how long/traffic there" work
        state.nav_last_location  = dest
        state.pending_destination = dest   # consumed by main.py on affirmative

        return {
            "reply":  f"The nearest {place_type} is {dest}, about {distance} away — {duration} drive. Would you like me to navigate there?",
            "action": "REPLY",
            "data":   {"destination": dest, "distance": distance, "duration": duration}
        }
    except Exception as e:
        logger.error(f"places_action error: {e}")
        return {
            "reply":  f"I couldn't find a {place_type} near you right now.",
            "action": "ERROR",
            "data":   {"error": str(e)}
        }