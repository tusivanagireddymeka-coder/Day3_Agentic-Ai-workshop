"""Pydantic schemas for requests, agent I/O, validation, and final reports."""

from datetime import date, datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator

from config import Config


TravelStyleType = Literal["Budget", "Standard", "Luxury", "Adventure", "Family"]


class UserTravelRequest(BaseModel):
    """Validated user travel planning inputs."""

    starting_location: str = Field(..., min_length=2, max_length=100)
    destination_preference: str = Field(..., min_length=2, max_length=120)
    budget_inr: float = Field(..., ge=1000, le=10_000_000)
    num_travelers: int = Field(..., ge=1, le=50)
    duration_days: int = Field(..., ge=1, le=30)
    start_date: str = Field(..., description="ISO date YYYY-MM-DD")
    travel_style: TravelStyleType = Field(default="Standard")
    preferred_transportation: str = Field(default="Flexible / Mixed", min_length=2, max_length=80)
    accommodation_preference: str = Field(default="Budget Hotel / Homestay", min_length=2, max_length=80)
    interests: List[str] = Field(default_factory=lambda: ["Sightseeing", "Local Food", "Culture"])
    llm_model: str = Field(default=Config.DEFAULT_LLM_MODEL)
    use_live_apis: bool = Field(default=Config.ENABLE_LIVE_EXTERNAL_APIS)
    selected_destination_override: Optional[str] = Field(default=None)
    traveler_name: Optional[str] = Field(default="Guest Traveler", max_length=80)

    @field_validator("starting_location", "destination_preference", "preferred_transportation", "accommodation_preference")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Field must contain at least 2 non-whitespace characters.")
        return cleaned

    @field_validator("start_date")
    @classmethod
    def validate_start_date(cls, value: str) -> str:
        cleaned = value.strip()
        try:
            datetime.strptime(cleaned, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("start_date must be in YYYY-MM-DD format.") from exc
        return cleaned

    @field_validator("interests", mode="before")
    @classmethod
    def parse_interests(cls, value: Any) -> List[str]:
        if isinstance(value, str):
            items = [item.strip() for item in value.split(",") if item.strip()]
            return items or ["Sightseeing", "Local Food"]
        if isinstance(value, list):
            items = [str(item).strip() for item in value if str(item).strip()]
            return items or ["Sightseeing", "Local Food"]
        return ["Sightseeing", "Local Food"]

    @field_validator("llm_model", mode="before")
    @classmethod
    def default_model_if_blank(cls, value: Any) -> str:
        if not value or not str(value).strip():
            return Config.DEFAULT_LLM_MODEL
        return str(value).strip()


class DestinationRecommendation(BaseModel):
    """Structured recommendation for a single destination produced by Destination Agent."""

    destination_name: str = Field(..., min_length=2)
    state_or_region: str = Field(default="India")
    description: str = Field(..., min_length=10)
    main_attractions: List[str] = Field(default_factory=list, min_length=1)
    hidden_gems: List[str] = Field(default_factory=list)
    recommended_activities: List[str] = Field(default_factory=list)
    estimated_travel_distance_km: float = Field(..., ge=0)
    estimated_travel_distance_text: str = Field(...)
    estimated_days: int = Field(..., ge=1, le=30)
    estimated_min_budget_inr: float = Field(..., ge=500)
    suitability_score: int = Field(..., ge=0, le=100)
    seasonal_weather_note: str = Field(default="Seasonal AI estimate; verify closer to departure.")
    reasons_for_recommendation: List[str] = Field(default_factory=list, min_length=1)
    data_source: str = Field(default="AI Estimate")
    verified_coordinates: Optional[Dict[str, float]] = Field(default=None)
    verified_weather_summary: Optional[str] = Field(default=None)


class DestinationAgentOutput(BaseModel):
    """Full output returned by Destination Agent."""

    agent_name: str = Field(default="Destination Agent")
    selected_primary_destination: str
    recommendations: List[DestinationRecommendation] = Field(..., min_length=1)
    analysis_summary: str
    used_fallback: bool = Field(default=False)
    model_used: str = Field(default=Config.DEFAULT_LLM_MODEL)


class BudgetAlternative(BaseModel):
    """Cost optimization comparison between standard/expensive and economical choices."""

    category: str
    standard_option: str
    standard_cost_inr: float = Field(..., ge=0)
    economical_option: str
    economical_cost_inr: float = Field(..., ge=0)
    potential_savings_inr: float = Field(..., ge=0)


class BudgetBreakdown(BaseModel):
    """Detailed expense breakdown produced and reconciled by Budget Agent."""

    transportation_inr: float = Field(..., ge=0)
    accommodation_inr: float = Field(..., ge=0)
    food_inr: float = Field(..., ge=0)
    activities_sightseeing_inr: float = Field(..., ge=0)
    local_transportation_inr: float = Field(..., ge=0)
    miscellaneous_inr: float = Field(..., ge=0)
    emergency_reserve_inr: float = Field(..., ge=0)
    total_estimated_inr: float = Field(..., ge=0)
    user_budget_inr: float = Field(..., ge=0)
    remaining_budget_inr: float
    per_person_inr: float = Field(..., ge=0)
    within_budget: bool
    budget_utilization_pct: float = Field(..., ge=0)
    accommodation_nights: int = Field(..., ge=0)
    daily_activity_budget_cap_inr: float = Field(..., ge=0)
    daily_food_budget_cap_inr: float = Field(..., ge=0)
    price_label: str = Field(default="AI Estimate (Unverified — verify bookings before purchase)")


class BudgetAgentOutput(BaseModel):
    """Full output returned by Budget Agent."""

    agent_name: str = Field(default="Budget Agent")
    destination_name: str
    breakdown: BudgetBreakdown
    expensive_vs_economical_alternatives: List[BudgetAlternative] = Field(default_factory=list)
    optimization_notes: List[str] = Field(default_factory=list)
    optimization_applied: bool = Field(default=False)
    used_fallback: bool = Field(default=False)
    model_used: str = Field(default=Config.DEFAULT_LLM_MODEL)


class ActivitySlot(BaseModel):
    """Single scheduled activity or sightseeing block."""

    time_range: str
    title: str
    description: str
    location: str
    estimated_cost_inr: float = Field(default=0.0, ge=0)
    travel_time_minutes: int = Field(default=15, ge=0)


class MealSuggestion(BaseModel):
    """Meal recommendation for breakfast, lunch, or dinner."""

    meal_type: Literal["Breakfast", "Lunch", "Dinner"]
    suggestion: str
    area_or_spot: str
    estimated_cost_inr: float = Field(default=0.0, ge=0)


class DayItinerary(BaseModel):
    """Single day schedule generated by Itinerary Agent."""

    day_number: int = Field(..., ge=1)
    date: str
    theme: str
    morning_activities: List[ActivitySlot] = Field(default_factory=list)
    afternoon_activities: List[ActivitySlot] = Field(default_factory=list)
    evening_activities: List[ActivitySlot] = Field(default_factory=list)
    places_to_visit: List[str] = Field(default_factory=list)
    food_suggestions: List[MealSuggestion] = Field(default_factory=list)
    transportation_requirements: str
    rest_and_flex_time: str = Field(default="45-60 mins buffer for rest, tea break, and flexible exploration.")
    estimated_activity_cost_inr: float = Field(default=0.0, ge=0)
    daily_food_cost_inr: float = Field(default=0.0, ge=0)
    daily_local_transport_cost_inr: float = Field(default=0.0, ge=0)
    daily_expenditure_inr: float = Field(default=0.0, ge=0)

    @model_validator(mode="after")
    def ensure_daily_sum(self) -> "DayItinerary":
        computed = round(
            self.estimated_activity_cost_inr
            + self.daily_food_cost_inr
            + self.daily_local_transport_cost_inr,
            2,
        )
        if self.daily_expenditure_inr <= 0 or abs(self.daily_expenditure_inr - computed) > 1.0:
            self.daily_expenditure_inr = computed
        return self


class ItineraryAgentOutput(BaseModel):
    """Full output returned by Itinerary Agent."""

    agent_name: str = Field(default="Itinerary Agent")
    destination_name: str
    days: List[DayItinerary] = Field(..., min_length=1)
    total_itinerary_variable_cost_inr: float = Field(default=0.0, ge=0)
    travel_tips: List[str] = Field(default_factory=list)
    packing_suggestions: List[str] = Field(default_factory=list)
    schedule_notes: str = Field(default="")
    used_fallback: bool = Field(default=False)
    model_used: str = Field(default=Config.DEFAULT_LLM_MODEL)


class AgentExecutionLogEntry(BaseModel):
    """Audit log entry for a single agent or coordinator step."""

    agent_name: str
    stage: str
    status: Literal["started", "completed", "warning", "retrying", "failed"]
    attempt: int = 1
    duration_ms: int = 0
    model_used: str = ""
    used_fallback: bool = False
    input_summary: str = ""
    output_summary: str = ""
    error_message: str = ""
    timestamp: str = Field(default_factory=lambda: datetime.utcnow().isoformat() + "Z")


class FinalTravelReport(BaseModel):
    """Complete assembled multi-agent travel report."""

    plan_id: str
    title: str
    created_at: str
    user_request: UserTravelRequest
    destination_output: DestinationAgentOutput
    selected_destination: DestinationRecommendation
    budget_output: BudgetAgentOutput
    itinerary_output: ItineraryAgentOutput
    accommodation_suggestions: List[str] = Field(default_factory=list)
    transportation_recommendations: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    execution_logs: List[AgentExecutionLogEntry] = Field(default_factory=list)
    disclaimer: str = Field(
        default=(
            "All prices, travel times, and seasonal notes are AI-generated estimates unless explicitly marked "
            "as verified from OpenStreetMap or Open-Meteo. Verify live tickets, hotel availability, and local conditions before booking."
        )
    )
