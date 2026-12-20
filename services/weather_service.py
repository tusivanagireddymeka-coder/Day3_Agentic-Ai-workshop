"""Optional Open-Meteo weather integration (never fabricates live forecasts)."""

from datetime import date, datetime, timedelta
from typing import Any, Dict, Optional

import requests

from config import Config


class WeatherService:
    """Fetches real forecast via Open-Meteo only when within valid forecast range."""

    def __init__(
        self,
        enabled: bool = Config.ENABLE_LIVE_EXTERNAL_APIS,
        timeout: float = Config.EXTERNAL_API_TIMEOUT,
    ) -> None:
        self.enabled = enabled
        self.timeout = timeout

    def get_forecast_if_available(
        self, lat: Optional[float], lon: Optional[float], start_date_str: str, duration_days: int
    ) -> Dict[str, Any]:
        """Return verified Open-Meteo forecast if date is within ~16 days, else honest status."""
        if not self.enabled or lat is None or lon is None:
            return {
                "verified": False,
                "summary": "Live weather integration disabled or coordinates unavailable; using seasonal AI guidance.",
            }

        try:
            start_dt = datetime.strptime(start_date_str, "%Y-%m-%d").date()
        except ValueError:
            return {"verified": False, "summary": "Invalid travel date for weather lookup."}

        today = date.today()
        delta_days = (start_dt - today).days
        if delta_days < 0 or delta_days > 14:
            return {
                "verified": False,
                "summary": (
                    f"Trip start date ({start_date_str}) is outside Open-Meteo's 16-day live forecast window. "
                    "Showing AI seasonal climate note instead of fabricated live weather."
                ),
            }

        end_dt = min(start_dt + timedelta(days=duration_days - 1), today + timedelta(days=15))
        try:
            resp = requests.get(
                Config.OPEN_METEO_FORECAST_URL,
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                    "timezone": "auto",
                    "start_date": start_dt.isoformat(),
                    "end_date": end_dt.isoformat(),
                },
                timeout=self.timeout,
            )
            resp.raise_for_status()
            daily = resp.json().get("daily", {})
            tmax = daily.get("temperature_2m_max", [])
            tmin = daily.get("temperature_2m_min", [])
            rain = daily.get("precipitation_probability_max", [])
            if not tmax:
                return {"verified": False, "summary": "No forecast data returned by Open-Meteo."}

            avg_max = round(sum(tmax) / len(tmax), 1)
            avg_min = round(sum(tmin) / len(tmin), 1) if tmin else avg_max
            max_rain = max(rain) if rain else 0
            return {
                "verified": True,
                "summary": (
                    f"Open-Meteo Verified Forecast ({start_dt} to {end_dt}): "
                    f"{avg_min}°C to {avg_max}°C, max rain probability {max_rain}%."
                ),
            }
        except Exception:
            return {
                "verified": False,
                "summary": "Open-Meteo unavailable right now; using seasonal AI guidance.",
            }
