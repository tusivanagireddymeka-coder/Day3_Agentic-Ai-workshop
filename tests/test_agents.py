"""Independent unit tests for DestinationAgent, BudgetAgent, and ItineraryAgent."""

from unittest.mock import MagicMock

from agents.budget_agent import BudgetAgent
from agents.destination_agent import DestinationAgent
from agents.itinerary_agent import ItineraryAgent
from models.schemas import (
    BudgetAgentOutput,
    BudgetBreakdown,
    DestinationAgentOutput,
    DestinationRecommendation,
    UserTravelRequest,
)
from services.llm_service import LLMCallResult, OllamaLLMService


def _offline_llm_mock() -> OllamaLLMService:
    mock = MagicMock(spec=OllamaLLMService)
    mock.generate_structured.return_value = LLMCallResult(
        success=False,
        data=None,
        raw_text="",
        model_used="qwen2.5:3b",
        attempts=0,
        duration_ms=5,
        error="Ollama not running (simulated offline test)",
        used_fallback=True,
    )
    return mock


def test_destination_agent_fallback_and_rejection():
    req = UserTravelRequest(
        starting_location="Hyderabad",
        destination_preference="Goa",
        budget_inr=25000,
        num_travelers=2,
        duration_days=4,
        start_date="2026-12-20",
        travel_style="Budget",
    )
    agent = DestinationAgent(llm_service=_offline_llm_mock())
    res = agent.run(req)
    assert res.output.selected_primary_destination == "Goa"
    assert len(res.output.recommendations) >= 2
    assert res.output.used_fallback is True

    # Ensure rejected destinations are never returned
    res2 = agent.run(req, rejected_destinations=["Goa"], feedback_reason="Too far for tight budget")
    names = [r.destination_name for r in res2.output.recommendations]
    assert "Goa" not in names


def test_destination_agent_live_llm_mock():
    req = UserTravelRequest(
        starting_location="Bengaluru",
        destination_preference="Any suitable destination",
        budget_inr=50000,
        num_travelers=4,
        duration_days=5,
        start_date="2026-12-20",
    )
    fake_output = DestinationAgentOutput(
        selected_primary_destination="Coorg",
        analysis_summary="Coorg is scenic and fits a 5-day group budget.",
        recommendations=[
            DestinationRecommendation(
                destination_name="Coorg",
                state_or_region="Karnataka",
                description="Misty coffee estates and waterfalls in the Western Ghats.",
                main_attractions=["Abbey Falls", "Raja's Seat", "Dubare Elephant Camp"],
                hidden_gems=["Mandalpatti"],
                recommended_activities=["Coffee estate walk"],
                estimated_travel_distance_km=265.0,
                estimated_travel_distance_text="~265 km (5-6 hrs by road)",
                estimated_days=5,
                estimated_min_budget_inr=36000.0,
                suitability_score=92,
                reasons_for_recommendation=["Close to Bengaluru", "Ideal for groups"],
            )
        ],
    )
    mock_llm = MagicMock(spec=OllamaLLMService)
    mock_llm.generate_structured.return_value = LLMCallResult(
        success=True,
        data=fake_output,
        raw_text="{}",
        model_used="qwen2.5:3b",
        attempts=1,
        duration_ms=420,
        used_fallback=False,
    )
    agent = DestinationAgent(llm_service=mock_llm)
    res = agent.run(req)
    assert res.output.used_fallback is False
    assert res.output.selected_primary_destination == "Coorg"


def test_budget_agent_reconciliation_and_optimization():
    req = UserTravelRequest(
        starting_location="Guntur",
        destination_preference="Hill stations",
        budget_inr=15000,
        num_travelers=2,
        duration_days=3,
        start_date="2026-12-22",
        travel_style="Budget",
        preferred_transportation="Train",
        accommodation_preference="Budget Hotel / Homestay",
    )
    dest = DestinationAgent(llm_service=_offline_llm_mock()).run(req).output.recommendations[0]
    budget_agent = BudgetAgent(llm_service=_offline_llm_mock())
    res = budget_agent.run(req, dest, optimize_for_budget=True, optimization_feedback="Keep under ₹15,000")
    b = res.output.breakdown

    expected_sum = round(
        b.transportation_inr
        + b.accommodation_inr
        + b.food_inr
        + b.activities_sightseeing_inr
        + b.local_transportation_inr
        + b.miscellaneous_inr
        + b.emergency_reserve_inr,
        2,
    )
    assert abs(b.total_estimated_inr - expected_sum) < 0.05
    assert abs(b.remaining_budget_inr - (req.budget_inr - b.total_estimated_inr)) < 0.05
    assert b.within_budget is True
    assert len(res.output.expensive_vs_economical_alternatives) >= 2


def test_itinerary_agent_days_and_dates():
    req = UserTravelRequest(
        starting_location="Hyderabad",
        destination_preference="Goa",
        budget_inr=25000,
        num_travelers=2,
        duration_days=4,
        start_date="2026-12-20",
    )
    dest = DestinationAgent(llm_service=_offline_llm_mock()).run(req).output.recommendations[0]
    budget = BudgetAgent(llm_service=_offline_llm_mock()).run(req, dest).output
    itin_res = ItineraryAgent(llm_service=_offline_llm_mock()).run(req, dest, budget)

    assert len(itin_res.output.days) == 4
    assert [d.date for d in itin_res.output.days] == [
        "2026-12-20",
        "2026-12-21",
        "2026-12-22",
        "2026-12-23",
    ]
    for day in itin_res.output.days:
        assert len(day.food_suggestions) == 3
        assert day.morning_activities or day.afternoon_activities or day.evening_activities
