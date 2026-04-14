# ActionHandlers/weather_handler.py
import sys, os, re
from typing import Optional  # FIXED: moved to top
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for p in [_HERE, _ROOT]:
    if p not in sys.path:
        sys.path.insert(0, p)

import logging
import conversation_store
from conversation_store import Session
from FetchServices import fetch_weather
from Generate import generate_response_weather

logger = logging.getLogger(__name__)

_CITY_RE    = re.compile(r'\b(?:in|for|at|of)\s+([A-Z][a-zA-Z\s]{1,25}?)(?:\s*[?!.]|$)',
                          re.IGNORECASE)
_SKIP_WORDS = {"there","here","it","outside","today","tomorrow","night","morning","evening"}


def _extract_city_from_text(text: str) -> str | None:
    match = _CITY_RE.search(text)
    if match:
        city = match.group(1).strip()
        if city.lower() not in _SKIP_WORDS and len(city) > 1:
            return city
    return None


def _get_origin_coords(user_location: dict):
    lat = user_location.get("latitude")
    lon = user_location.get("longitude")
    if lat is not None and lon is not None:
        return float(lat), float(lon)
    return None


def _resolve_city(routeInfo: dict, state: Session) -> str | None:
    entities     = routeInfo.get("entities", {})
    is_dependent = routeInfo.get("is_dependent", False)
    city         = entities.get("destination")
    if not city and is_dependent:
        city = state.weather_last_location
    if city and city.strip():
        return city.strip()
    return None


def weather_action(routeInfo: dict, text: str, session_id: str,
                   user_id: Optional[str] = None) -> dict:
    state         = conversation_store.get_session(session_id=session_id, user_id=user_id)
    user_location = routeInfo.get("user_location", {})
    coords        = _get_origin_coords(user_location)

    city = _resolve_city(routeInfo, state)
    if not city:
        city = _extract_city_from_text(text)

    if city:
        weather_data = fetch_weather.get_weather_report(city)
        if "error" in weather_data:
            if coords:
                logger.info(f"City '{city}' not found, falling back to GPS")
                weather_data = fetch_weather.get_weather_by_coordinates(*coords)
            else:
                return {"reply": f"I couldn't find weather for {city}. Could you check the city name?",
                        "action": "CLARIFY", "data": {"city": city}}
    elif coords:
        weather_data = fetch_weather.get_weather_by_coordinates(*coords)
    else:
        return {"reply": "Which city would you like the weather for?",
                "action": "CLARIFY", "data": {"missing": "city"}}

    if "error" in weather_data:
        return {"reply": "I'm having trouble fetching the weather right now.",
                "action": "ERROR", "data": weather_data}

    reply_text    = generate_response_weather.summarize(weather=weather_data, user_query=text)
    resolved_city = weather_data.get("city")
    if resolved_city:
        state.weather_last_location = resolved_city

    return {"reply": reply_text, "action": "REPLY", "data": weather_data}