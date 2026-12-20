"""Optional OpenStreetMap (Nominatim & Overpass) adapter for geocoding, distance, and POIs."""

import math
from typing import Any, Dict, List, Optional

import requests

from config import Config


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


class MapsService:
    """Graceful optional wrapper around Nominatim and Overpass API."""

    def __init__(
        self,
        enabled: bool = Config.ENABLE_LIVE_EXTERNAL_APIS,
        timeout: float = Config.EXTERNAL_API_TIMEOUT,
    ) -> None:
        self.enabled = enabled
        self.timeout = timeout
        self.headers = {"User-Agent": Config.OSM_USER_AGENT}

    def geocode(self, place_name: str) -> Optional[Dict[str, Any]]:
        """Resolve latitude/longitude for a place name via Nominatim if enabled."""
        if not self.enabled or not place_name.strip():
            return None
        try:
            resp = requests.get(
                Config.NOMINATIM_URL,
                params={"q": place_name, "format": "json", "limit": 1},
                headers=self.headers,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            results = resp.json()
            if not results:
                return None
            top = results[0]
            return {
                "lat": round(float(top["lat"]), 4),
                "lon": round(float(top["lon"]), 4),
                "display_name": top.get("display_name", place_name),
                "verified": True,
            }
        except Exception:
            return None

    def estimate_route_distance_km(
        self, origin: str, destination: str
    ) -> Optional[Dict[str, Any]]:
        """Estimate road-adjusted distance (~1.22x straight line) using OSM coordinates."""
        if not self.enabled:
            return None
        orig_geo = self.geocode(origin)
        dest_geo = self.geocode(destination)
        if not orig_geo or not dest_geo:
            return None
        crow_km = haversine_km(
            orig_geo["lat"], orig_geo["lon"], dest_geo["lat"], dest_geo["lon"]
        )
        road_est_km = round(crow_km * 1.22, 1)
        return {
            "straight_line_km": round(crow_km, 1),
            "estimated_road_km": road_est_km,
            "origin_coords": orig_geo,
            "destination_coords": dest_geo,
            "source": "OpenStreetMap Nominatim (road distance estimated via 1.22x factor)",
        }

    def fetch_nearby_pois(
        self, lat: float, lon: float, radius_m: int = 8000, limit: int = 6
    ) -> List[str]:
        """Query Overpass API for tourism attractions near coordinates."""
        if not self.enabled:
            return []
        query = (
            f"[out:json][timeout:5];"
            f'(node["tourism"~"attraction|viewpoint|museum|heritage"](around:{radius_m},{lat},{lon}););'
            f"out body {limit};"
        )
        try:
            resp = requests.post(
                Config.OVERPASS_URL,
                data={"data": query},
                headers=self.headers,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            elements = resp.json().get("elements", [])
            names: List[str] = []
            for el in elements:
                name = el.get("tags", {}).get("name")
                if name and name not in names:
                    names.append(name)
            return names[:limit]
        except Exception:
            return []
