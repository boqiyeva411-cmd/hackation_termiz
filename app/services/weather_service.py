from __future__ import annotations

import time
from threading import Lock
from typing import Any

import requests

from ..config import Config


WEATHER_CODES_UZ = {
    0: "Ochiq osmon",
    1: "Asosan ochiq",
    2: "Qisman bulutli",
    3: "Bulutli",
    45: "Tuman",
    48: "Muzlama tuman",
    51: "Yengil mayda yomg‘ir",
    53: "O‘rtacha mayda yomg‘ir",
    55: "Kuchli mayda yomg‘ir",
    56: "Yengil muzlovchi yomg‘ir",
    57: "Kuchli muzlovchi yomg‘ir",
    61: "Yengil yomg‘ir",
    63: "O‘rtacha yomg‘ir",
    65: "Kuchli yomg‘ir",
    66: "Yengil muzlovchi yomg‘ir",
    67: "Kuchli muzlovchi yomg‘ir",
    71: "Yengil qor",
    73: "O‘rtacha qor",
    75: "Kuchli qor",
    77: "Qor donachalari",
    80: "Yengil yomg‘irli jala",
    81: "O‘rtacha yomg‘irli jala",
    82: "Kuchli yomg‘irli jala",
    85: "Yengil qorli jala",
    86: "Kuchli qorli jala",
    95: "Momaqaldiroq",
    96: "Momaqaldiroq va yengil do‘l",
    97: "Kuchli momaqaldiroq",
    99: "Momaqaldiroq va kuchli do‘l",
}

_CACHE: dict[tuple[float, float], tuple[float, dict[str, Any]]] = {}
_CACHE_LOCK = Lock()
CACHE_TTL = 10 * 60


def _coordinates(latitude: float | None, longitude: float | None) -> tuple[float, float, bool]:
    try:
        lat = float(latitude) if latitude is not None else Config.DEFAULT_LATITUDE
        lon = float(longitude) if longitude is not None else Config.DEFAULT_LONGITUDE
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError
        return round(lat, 4), round(lon, 4), True
    except (TypeError, ValueError):
        return Config.DEFAULT_LATITUDE, Config.DEFAULT_LONGITUDE, False


def _fallback_weather(latitude: float, longitude: float, source: str = "fallback") -> dict[str, Any]:
    return {
        "latitude": latitude,
        "longitude": longitude,
        "temperature_2m": None,
        "relative_humidity_2m": None,
        "weather_code": None,
        "description": "Ob-havo ma’lumoti vaqtincha mavjud emas",
        "cloud_cover": None,
        "shortwave_radiation": None,
        "wind_speed_10m": None,
        "precipitation": None,
        "is_day": None,
        "source": source,
        "fetched_at": None,
    }


def get_weather(latitude: float | None = None, longitude: float | None = None) -> dict[str, Any]:
    lat, lon, valid = _coordinates(latitude, longitude)
    if not valid:
        lat, lon = Config.DEFAULT_LATITUDE, Config.DEFAULT_LONGITUDE

    key = (lat, lon)
    now = time.time()
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached and now - cached[0] < CACHE_TTL:
            return dict(cached[1])

    params = {
        "latitude": lat,
        "longitude": lon,
        "current": ",".join([
            "temperature_2m",
            "relative_humidity_2m",
            "weather_code",
            "cloud_cover",
            "shortwave_radiation",
            "wind_speed_10m",
            "precipitation",
            "is_day",
        ]),
        "timezone": "auto",
    }

    try:
        response = requests.get(Config.WEATHER_API_URL, params=params, timeout=6)
        response.raise_for_status()
        payload = response.json()
        current = payload.get("current", {})
        result = {
            "latitude": lat,
            "longitude": lon,
            "temperature_2m": current.get("temperature_2m"),
            "relative_humidity_2m": current.get("relative_humidity_2m"),
            "weather_code": current.get("weather_code"),
            "description": WEATHER_CODES_UZ.get(int(current["weather_code"]), "Noma’lum ob-havo") if current.get("weather_code") is not None else "Noma’lum ob-havo",
            "cloud_cover": current.get("cloud_cover"),
            "shortwave_radiation": current.get("shortwave_radiation"),
            "wind_speed_10m": current.get("wind_speed_10m"),
            "precipitation": current.get("precipitation"),
            "is_day": current.get("is_day"),
            "source": "open-meteo",
            "fetched_at": payload.get("current", {}).get("time"),
        }
    except (requests.RequestException, ValueError, TypeError, KeyError):
        result = _fallback_weather(lat, lon)

    with _CACHE_LOCK:
        _CACHE[key] = (now, result)
    return dict(result)


def greenhouse_weather_context(weather):
    return {"air_temp":weather.get("temperature_2m"),"air_humidity":weather.get("relative_humidity_2m"),"source":weather.get("source")}
