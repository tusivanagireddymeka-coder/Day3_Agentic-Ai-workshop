"""Application configuration for the Multi-Agent AI Travel Planner."""

import os
from dataclasses import dataclass
from typing import Dict, List


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_DIR = os.path.join(BASE_DIR, "database")
DATABASE_PATH = os.getenv(
    "TRAVEL_PLANNER_DB", os.path.join(DATABASE_DIR, "travel_planner.db")
)


@dataclass(frozen=True)
class ModelProfile:
    """Hardware and runtime profile for a recommended local Ollama model."""

    name: str
    display_name: str
    quantization: str
    disk_size_gb: float
    ram_required_gb: float
    speed_tier: str
    notes: str


RECOMMENDED_MODELS: List[ModelProfile] = [
    ModelProfile(
        name="qwen2.5:3b",
        display_name="Qwen 2.5 (3B - Q4_K_M)",
        quantization="Q4_K_M",
        disk_size_gb=1.9,
        ram_required_gb=3.2,
        speed_tier="Balanced (Recommended for i5 / 8 GB RAM)",
        notes="Strong structured JSON adherence and multilingual/Indian geography awareness.",
    ),
    ModelProfile(
        name="llama3.2:3b",
        display_name="Llama 3.2 (3B - Q4_K_M)",
        quantization="Q4_K_M",
        disk_size_gb=2.0,
        ram_required_gb=3.4,
        speed_tier="Balanced",
        notes="Good instruction following; fits comfortably within 8 GB system RAM.",
    ),
    ModelProfile(
        name="qwen2.5:1.5b",
        display_name="Qwen 2.5 (1.5B - Q4_K_M)",
        quantization="Q4_K_M",
        disk_size_gb=1.0,
        ram_required_gb=1.8,
        speed_tier="Fastest (Low-RAM safe)",
        notes="Ideal if browser/IDE tabs consume extra RAM on an 8 GB laptop.",
    ),
    ModelProfile(
        name="llama3.2:1b",
        display_name="Llama 3.2 (1B - Q4_K_M)",
        quantization="Q4_K_M",
        disk_size_gb=1.3,
        ram_required_gb=1.8,
        speed_tier="Fast",
        notes="Ultra-lightweight fallback model for quick CPU inference.",
    ),
]


class Config:
    """Central runtime configuration."""

    APP_NAME = "VoyageMind AI"
    APP_TAGLINE = "Multi-Agent Autonomous Travel Planning System"
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "voyagemind-local-dev-key-change-me")
    HOST = os.getenv("FLASK_HOST", "127.0.0.1")
    PORT = int(os.getenv("FLASK_PORT", "5000"))
    DEBUG = os.getenv("FLASK_DEBUG", "false").lower() == "true"

    # Database
    DATABASE_DIR = DATABASE_DIR
    DATABASE_PATH = DATABASE_PATH

    # Ollama Local LLM Settings
    OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    DEFAULT_LLM_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    LLM_HEALTH_TIMEOUT = float(os.getenv("LLM_HEALTH_TIMEOUT", "2.0"))
    LLM_REQUEST_TIMEOUT = float(os.getenv("LLM_REQUEST_TIMEOUT", "90.0"))
    LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.35"))
    MAX_LLM_RETRIES = int(os.getenv("MAX_LLM_RETRIES", "2"))

    # Multi-Agent Coordinator Guardrails (prevent infinite loops)
    MAX_DESTINATION_RETRIES = 2
    MAX_BUDGET_OPTIMIZATION_LOOPS = 2
    MAX_ITINERARY_REOPTIMIZATION_LOOPS = 2
    MIN_DESTINATION_SUITABILITY_SCORE = 45

    # Optional External APIs (OpenStreetMap / Open-Meteo)
    ENABLE_LIVE_EXTERNAL_APIS = (
        os.getenv("ENABLE_LIVE_EXTERNAL_APIS", "false").lower() == "true"
    )
    EXTERNAL_API_TIMEOUT = float(os.getenv("EXTERNAL_API_TIMEOUT", "6.0"))
    NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
    OVERPASS_URL = "https://overpass-api.de/api/interpreter"
    OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
    OSM_USER_AGENT = "VoyageMind-AI-Travel-Planner/1.0 (local-educational-app)"

    @staticmethod
    def get_model_catalog() -> List[Dict[str, object]]:
        """Serialize recommended models for API/UI consumption."""
        return [
            {
                "name": m.name,
                "display_name": m.display_name,
                "quantization": m.quantization,
                "disk_size_gb": m.disk_size_gb,
                "ram_required_gb": m.ram_required_gb,
                "speed_tier": m.speed_tier,
                "notes": m.notes,
            }
            for m in RECOMMENDED_MODELS
        ]
