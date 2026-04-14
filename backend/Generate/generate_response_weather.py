# Generate/generate_response_weather.py
# FIX: Pure rule-based formatter — no LLM. TinyLlama was echoing system prompt
# boilerplate into real responses. This is deterministic, instant, zero hallucination.
from __future__ import annotations

def _asks(query: str, keywords: list[str]) -> bool:
    return any(k in query for k in keywords)

def summarize(weather: dict, user_query: str) -> str:
    if not weather:
        return "I couldn't get the weather data right now."

    city        = weather.get("city", "your location")
    temp        = weather.get("temperature_c")
    feels       = weather.get("feels_like_c")
    humidity    = weather.get("humidity")
    description = (weather.get("description") or "").lower()
    wind        = weather.get("wind_speed")
    is_hot      = weather.get("is_hot", False)
    is_cold     = weather.get("is_cold", False)
    is_rainy    = weather.get("is_rainy", False)
    is_cloudy   = weather.get("is_cloudy", False)
    is_clear    = weather.get("is_clear", False)

    q = (user_query or "").lower()

    if _asks(q, ["rain", "raining", "drizzle", "umbrella"]):
        if is_rainy:
            return f"Yes, it's {description} in {city} right now. Carry an umbrella."
        return f"No rain expected in {city} right now. It's {description}."

    if _asks(q, ["hot", "heat", "warm"]):
        if is_hot:
            return f"Yes, it's quite hot in {city} — {temp}°C, feels like {feels}°C."
        return f"Not particularly hot in {city}. The temperature is {temp}°C."

    if _asks(q, ["cold", "cool", "chilly"]):
        if is_cold:
            return f"Yes, it's cold in {city} — {temp}°C, feels like {feels}°C."
        return f"Not cold in {city}. It's {temp}°C right now."

    if _asks(q, ["cloud", "cloudy", "overcast"]):
        if is_cloudy:
            return f"Yes, cloudy in {city} right now — {description}."
        return f"Not cloudy in {city}. It's {description}."

    if _asks(q, ["clear", "sunny"]):
        if is_clear:
            return f"Clear skies in {city} right now. Great weather!"
        return f"Not fully clear in {city}. It's {description}."

    if _asks(q, ["humid", "humidity"]):
        return f"Humidity in {city} is {humidity}% right now."

    if _asks(q, ["wind", "windy"]):
        return f"Wind speed in {city} is {wind} m/s."

    if _asks(q, ["feel", "feels like"]):
        return f"It feels like {feels}°C in {city} right now."

    if _asks(q, ["temperature", "temp", "degree"]):
        return f"It's {temp}°C in {city} right now, feels like {feels}°C."

    # General summary
    parts = [f"It's {temp}°C in {city}"]
    if feels is not None and abs(feels - temp) >= 2:
        parts[0] += f", feels like {feels}°C"
    parts[0] += f" with {description}."
    if is_rainy:
        parts.append("Carry an umbrella.")
    elif is_hot:
        parts.append("It's quite hot — stay hydrated.")
    elif is_cold:
        parts.append("It's cold — dress warmly.")
    if humidity is not None and humidity > 80:
        parts.append(f"Humidity is high at {humidity}%.")
    return " ".join(parts)