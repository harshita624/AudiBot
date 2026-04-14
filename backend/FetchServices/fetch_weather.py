# FetchServices/fetch_weather.py
#
# FIX: Added _normalize_city() to correct TinyLlama misspellings before the
# API call. e.g. "Bhubaoneswar" → "Bhubaneswar", "Mumabi" → "Mumbai".
# Everything else is identical to your original.
#
import sys, os, difflib, requests
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for p in [_HERE, _ROOT]:
    if p not in sys.path:
        sys.path.insert(0, p)

API_KEY_PATH = Path("API Keys/openweather_api_key.txt")
if not API_KEY_PATH.exists():
    raise RuntimeError("OpenWeather API key not found.")
API_KEY = API_KEY_PATH.read_text().strip()

# ── City alias table — add more as needed ─────────────────────────────────────
_CITY_ALIASES: dict[str, list[str]] = {
    "Bhubaneswar":   ["bhubaneswar","bhubaneshwar","bhubaoneswar","bhuvaneshwar","bbsr"],
    "Mumbai":        ["mumbai","bombay","mumabi","mumbay"],
    "Delhi":         ["delhi","new delhi","dilli"],
    "Kolkata":       ["kolkata","calcutta","kolkatta"],
    "Chennai":       ["chennai","madras","chenai"],
    "Bangalore":     ["bangalore","bengaluru","banglore"],
    "Hyderabad":     ["hyderabad","hydrabad"],
    "Pune":          ["pune","poona"],
    "Cuttack":       ["cuttack","cuttak","katak"],
    "Puri":          ["puri"],
    "Ahmedabad":     ["ahmedabad","ahemdabad","ahmadabad"],
    "Jaipur":        ["jaipur"],
    "Lucknow":       ["lucknow","luckhnow"],
    "Visakhapatnam": ["visakhapatnam","vizag","vishakapatnam"],
    "Coimbatore":    ["coimbatore","kovai"],
    "Kochi":         ["kochi","cochin"],
    "Bhopal":        ["bhopal"],
    "Indore":        ["indore"],
    "Nagpur":        ["nagpur"],
    "Surat":         ["surat"],
    "Patna":         ["patna"],
}

_ALIAS_MAP: dict[str, str] = {}
for canonical, aliases in _CITY_ALIASES.items():
    _ALIAS_MAP[canonical.lower()] = canonical
    for alias in aliases:
        _ALIAS_MAP[alias.lower()] = canonical

def _normalize_city(city: str) -> str:
    """Correct LLM misspellings before hitting the weather API."""
    if not city:
        return city
    lower = city.lower().strip()
    if lower in _ALIAS_MAP:
        return _ALIAS_MAP[lower]
    matches = difflib.get_close_matches(lower, _ALIAS_MAP.keys(), n=1, cutoff=0.75)
    if matches:
        return _ALIAS_MAP[matches[0]]
    return city

def analyze_weather_conditions(temp, description):
    description = description.lower()
    return {
        "is_hot":    temp >= 32,
        "is_cold":   temp <= 15,
        "is_rainy":  "rain" in description or "drizzle" in description,
        "is_cloudy": "cloud" in description,
        "is_clear":  "clear" in description,
    }

def get_weather_report(city: str) -> dict:
    if not city:
        return {"error": "MISSING_CITY"}
    city = _normalize_city(city)   # ← FIX: correct before API call
    url = (f"http://api.openweathermap.org/data/2.5/weather"
           f"?q={city}&appid={API_KEY}&units=metric")
    try:
        response = requests.get(url, timeout=5)
        data     = response.json()
        if response.status_code != 200:
            return {"error": "CITY_NOT_FOUND", "city": city}
        temp        = round(data["main"]["temp"])
        description = data["weather"][0]["description"]
        return {
            "city":          data["name"],
            "temperature_c": temp,
            "feels_like_c":  round(data["main"]["feels_like"]),
            "humidity":      data["main"]["humidity"],
            "description":   description,
            "wind_speed":    data["wind"]["speed"],
            **analyze_weather_conditions(temp, description),
        }
    except requests.exceptions.RequestException as e:
        return {"error": "WEATHER_API_UNAVAILABLE", "details": str(e)}

def get_weather_by_coordinates(lat: float, lon: float) -> dict:
    if lat is None or lon is None:
        return {"error": "MISSING_COORDINATES"}
    url = (f"http://api.openweathermap.org/data/2.5/weather"
           f"?lat={lat}&lon={lon}&appid={API_KEY}&units=metric")
    try:
        response = requests.get(url, timeout=5)
        data     = response.json()
        if response.status_code != 200:
            return {"error": "LOCATION_NOT_FOUND", "lat": lat, "lon": lon}
        temp        = round(data["main"]["temp"])
        description = data["weather"][0]["description"]
        return {
            "city":          data.get("name", "Unknown"),
            "latitude":      lat,
            "longitude":     lon,
            "temperature_c": temp,
            "feels_like_c":  round(data["main"]["feels_like"]),
            "humidity":      data["main"]["humidity"],
            "description":   description,
            "wind_speed":    data["wind"]["speed"],
            **analyze_weather_conditions(temp, description),
        }
    except requests.exceptions.RequestException as e:
        return {"error": "WEATHER_API_UNAVAILABLE", "details": str(e)}