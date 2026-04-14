# FetchServices/fetch_maps.py
# ─────────────────────────────────────────────────────────────────────────────
# FIX: Previous version had  `from maps_engine import ...`  which caused the
# red ! (ImportError) because maps_engine.py does not exist in this project.
# This file is now fully self-contained — it talks to Google Maps directly.
# ─────────────────────────────────────────────────────────────────────────────
import re, sys, os, logging, googlemaps
from datetime import datetime, timedelta
from pathlib import Path

# Make sure backend/ root is on sys.path so sibling modules import cleanly
_HERE = Path(__file__).parent.resolve()          # .../backend/FetchServices/
_ROOT = _HERE.parent                              # .../backend/
for p in [str(_HERE), str(_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

logger = logging.getLogger(__name__)

# ── API Key ───────────────────────────────────────────────────────────────────
API_KEY_PATH = _ROOT / "API Keys" / "Google_maps_api_key.txt"
if not API_KEY_PATH.exists():
    raise RuntimeError(
        f"Google Maps API key not found at {API_KEY_PATH}\n"
        "Create:  backend/API Keys/Google_maps_api_key.txt  and paste your key."
    )
API_KEY = API_KEY_PATH.read_text().strip()
gmaps   = googlemaps.Client(key=API_KEY)

# ── Category keywords (nearest hospital / airport / etc.) ────────────────────
_CATEGORY_KEYWORDS = {
    "hospital","clinic","airport","bus stand","bus station","railway station",
    "train station","metro station","petrol pump","petrol station","fuel station",
    "gas station","pharmacy","chemist","police station","fire station","atm",
    "bank","school","college","restaurant","hotel","cafe","coffee shop","mall",
    "market","temple","church","mosque","park","stadium",
}
_PROXIMITY_PREFIXES = ("nearest ","closest ","nearby ","near ")

def _strip_proximity(text: str) -> str:
    t = text.lower().strip()
    for p in _PROXIMITY_PREFIXES:
        if t.startswith(p):
            return t[len(p):]
    return t

def _is_category_search(dest: str) -> bool:
    return _strip_proximity(dest) in _CATEGORY_KEYWORDS

def _get_city_name(lat: float, lon: float) -> str:
    try:
        res = gmaps.reverse_geocode((lat, lon), result_type=["locality"])
        if res:
            for comp in res[0].get("address_components", []):
                if "locality" in comp.get("types", []):
                    return comp["long_name"]
    except Exception as e:
        logger.warning(f"_get_city_name failed: {e}")
    return ""

def _resolve_category(keyword: str, lat: float, lon: float) -> str | None:
    cleaned = _strip_proximity(keyword)
    try:
        r      = gmaps.places_nearby(location={"lat": lat, "lng": lon},
                                     rank_by="distance", keyword=cleaned)
        places = r.get("results", [])
        if places:
            top  = places[0]
            name = top.get("name", "")
            vic  = top.get("vicinity", "")
            out  = f"{name}, {vic}" if vic else name
            logger.info(f"_resolve_category: '{keyword}' → '{out}'")
            return out
    except Exception as e:
        logger.warning(f"_resolve_category failed for '{keyword}': {e}")
    return None

def _resolve_named_place(name: str, lat: float, lon: float) -> str | None:
    city = _get_city_name(lat, lon)
    # Strategy 1: name + city suffix (beats global popularity bias)
    if city:
        try:
            r = gmaps.find_place(
                input=f"{name} {city}", input_type="textquery",
                fields=["name", "formatted_address"],
                location_bias=f"circle:50000@{lat},{lon}")
            cands = r.get("candidates", [])
            if cands:
                addr = cands[0].get("formatted_address", "")
                if addr:
                    logger.info(f"_resolve_named_place (city): '{name}' → '{addr}'")
                    return addr
        except Exception as e:
            logger.warning(f"_resolve_named_place city-query failed: {e}")
    # Strategy 2: name only + location bias
    try:
        r = gmaps.find_place(
            input=name, input_type="textquery",
            fields=["name", "formatted_address"],
            location_bias=f"circle:50000@{lat},{lon}")
        cands = r.get("candidates", [])
        if cands:
            addr = cands[0].get("formatted_address", "")
            if addr:
                logger.info(f"_resolve_named_place (bias): '{name}' → '{addr}'")
                return addr
    except Exception as e:
        logger.warning(f"_resolve_named_place bias-query failed: {e}")
    return None

def _bias_destination(destination: str, origin: str) -> str:
    """Resolve ambiguous destination to nearest local match using GPS origin."""
    try:
        lat, lon = [float(x.strip()) for x in origin.split(",")]
    except Exception:
        return destination
    resolved = (
        _resolve_category(destination, lat, lon)
        if _is_category_search(destination)
        else _resolve_named_place(destination, lat, lon)
    )
    if resolved:
        return resolved
    logger.info(f"_bias_destination: no result for '{destination}', using raw string")
    return destination

# ── Raw directions fetch ──────────────────────────────────────────────────────
def _fetch_directions(origin: str, destination: str,
                      alternatives: bool = True, traffic: bool = True) -> list:
    """
    Fetch driving directions from Google Maps.
    alternatives=True always — Google only returns them for routes >= ~5 km.
    departure_time is required to get duration_in_traffic.
    """
    kwargs = dict(origin=origin, destination=destination,
                  mode="driving", alternatives=alternatives)
    if traffic:
        kwargs["departure_time"] = datetime.now()
    result = gmaps.directions(**kwargs)
    logger.info(f"_fetch_directions: {len(result)} route(s) for '{destination}'")
    return result

# ── Route analysis ────────────────────────────────────────────────────────────
def _analyze_route(route: dict) -> dict:
    leg         = route["legs"][0]
    normal_sec  = leg["duration"]["value"]
    traffic_sec = leg.get("duration_in_traffic", {}).get("value", normal_sec)
    ratio       = traffic_sec / normal_sec
    if ratio <= 1.15:
        congestion = "CLEAR"
    elif ratio <= 1.40:
        congestion = "MODERATE"
    else:
        congestion = "HEAVY"
    return {
        "summary":          route.get("summary", ""),
        "distance_text":    leg["distance"]["text"],
        "distance_meters":  leg["distance"]["value"],
        "duration_text":    leg.get("duration_in_traffic", {}).get(
                                "text", leg["duration"]["text"]),
        "duration_seconds": traffic_sec,
        "delay_minutes":    max(0, int((traffic_sec - normal_sec) / 60)),
        "congestion":       congestion,
        "destination":      leg["end_address"].split(",")[0],
        "start_address":    leg["start_address"],
    }

# ── Step parser ───────────────────────────────────────────────────────────────
def _parse_steps(route: dict) -> list[dict]:
    try:
        parsed = []
        for step in route["legs"][0]["steps"]:
            html  = step["html_instructions"]
            s     = re.sub(r"</?(div|wbr)[^>]*>", " ", html, flags=re.IGNORECASE)
            instr = re.sub(r"<[^>]+>", "", s).strip()
            instr = re.sub(r" {2,}", " ", instr)
            parsed.append({"instruction": instr,
                           "distance":    step["distance"]["text"],
                           "duration":    step["duration"]["text"]})
        return parsed
    except (KeyError, IndexError) as e:
        logger.warning(f"_parse_steps failed: {e}")
        return []

# ── Public API (called by ActionHandlers) ────────────────────────────────────
def get_route_data(origin: str, destination: str, traffic: bool = False) -> dict:
    """Primary route + alternates + turn-by-turn steps in one call."""
    try:
        destination = _bias_destination(destination, origin)
        dirs = _fetch_directions(origin, destination, alternatives=True, traffic=traffic)
        if not dirs:
            return {"error": "NO_ROUTE_FOUND"}
        return {
            "origin":             origin,
            "destination":        destination,
            "traffic_query":      traffic,
            "primary_route":      _analyze_route(dirs[0]),
            "alternative_routes": [_analyze_route(r) for r in dirs[1:]],
            "steps":              _parse_steps(dirs[0]),
        }
    except Exception as e:
        logger.error(f"get_route_data failed: {e}")
        return {"error": "MAPS_API_ERROR", "details": str(e)}

def get_route_steps(origin: str, destination: str) -> list[dict]:
    """Turn-by-turn steps only (used as fallback by navigation_handler)."""
    try:
        destination = _bias_destination(destination, origin)
        dirs = _fetch_directions(origin, destination, alternatives=False, traffic=False)
        return _parse_steps(dirs[0]) if dirs else []
    except Exception as e:
        logger.error(f"get_route_steps failed: {e}")
        return []

def get_traffic_status(origin: str, destination: str) -> dict:
    """Real-time traffic: congestion level, delay, ETA."""
    try:
        destination = _bias_destination(destination, origin)
        dirs = _fetch_directions(origin, destination, alternatives=False, traffic=True)
        if not dirs:
            return {"error": "NO_ROUTE_FOUND"}
        analysis = _analyze_route(dirs[0])
        eta_dt   = datetime.now().replace(second=0, microsecond=0)
        eta_dt  += timedelta(seconds=analysis["duration_seconds"])
        analysis["eta"] = eta_dt.strftime("%I:%M %p").lstrip("0")
        return analysis
    except Exception as e:
        logger.error(f"get_traffic_status failed: {e}")
        return {"error": "MAPS_API_ERROR", "details": str(e)}

def get_distance_duration(origin: str, destination: str) -> dict:
    """Distance + free-flow travel time (no live traffic)."""
    try:
        destination = _bias_destination(destination, origin)
        dirs = _fetch_directions(origin, destination, alternatives=False, traffic=False)
        if not dirs:
            return {"error": "NO_ROUTE_FOUND"}
        leg = dirs[0]["legs"][0]
        return {
            "distance_text":    leg["distance"]["text"],
            "distance_meters":  leg["distance"]["value"],
            "duration_text":    leg["duration"]["text"],
            "duration_seconds": leg["duration"]["value"],
            "destination":      leg["end_address"].split(",")[0],
        }
    except Exception as e:
        logger.error(f"get_distance_duration failed: {e}")
        return {"error": "MAPS_API_ERROR", "details": str(e)}