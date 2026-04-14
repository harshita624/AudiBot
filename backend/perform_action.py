# perform_action.py — Central dispatcher
import sys, os
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from ActionHandlers import (navigation_handler, weather_handler,
                             traffic_status_handler, memory_handler,
                             places_handler)
from ActionHandlers.chitchat_handler import chat
from typing import Optional


def perform_action(routeInfo: dict, domain: str, original_text: str,
                   session_id: str, user_id: Optional[str] = None) -> dict:

    if domain == "DOMAIN_NAVIGATION":
        return navigation_handler.navigation_action(
            routeInfo=routeInfo, session_id=session_id, user_id=user_id)

    elif domain == "DOMAIN_WEATHER":
        return weather_handler.weather_action(
            routeInfo=routeInfo, text=original_text,
            session_id=session_id, user_id=user_id)

    elif domain == "DOMAIN_TRAFFIC_STATUS":
        return traffic_status_handler.traffic_status_action(
            routeInfo=routeInfo, text=original_text,
            session_id=session_id, user_id=user_id)

    elif domain == "DOMAIN_MEMORY":
        return memory_handler.memory_action(
            routeInfo=routeInfo, text=original_text,
            session_id=session_id, user_id=user_id)

    # FIX: new DOMAIN_PLACES handler
    elif domain == "DOMAIN_PLACES":
        return places_handler.places_action(
            routeInfo=routeInfo, text=original_text,
            session_id=session_id, user_id=user_id)

    elif domain == "DOMAIN_CHITCHAT":
        result = chat(text=original_text)
        if "action" not in result:
            result["action"] = "REPLY"
        return result

    else:
        result = chat(text=original_text)
        if "action" not in result:
            result["action"] = "REPLY"
        return result