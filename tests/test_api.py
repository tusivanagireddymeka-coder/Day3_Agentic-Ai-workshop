"""Flask API, HTML route, LLM retry, and Coordinator overrun loop tests."""

import json
import os
import time
from unittest.mock import MagicMock

from app import create_app
from models.database import DatabaseManager
from models.schemas import (
    BudgetAgentOutput,
    BudgetBreakdown,
    DayItinerary,
    DestinationAgentOutput,
    DestinationRecommendation,
    ItineraryAgentOutput,
    UserTravelRequest,
)
from orchestrator.travel_coordinator import TravelCoordinator
from services.llm_service import LLMCallResult, OllamaLLMService


def _offline_llm() -> OllamaLLMService:
    mock = MagicMock(spec=OllamaLLMService)
    mock.check_health.return_value = {
        "available": False,
        "base_url": "http://localhost:11434",
        "installed_models": [],
        "default_model": "qwen2.5:3b",
        "error": "Offline in unit test",
    }
    mock.generate_structured.return_value = LLMCallResult(
        success=False,
        data=None,
        raw_text="",
        model_used="qwen2.5:3b",
        attempts=0,
        duration_ms=2,
        error="Offline in unit test",
        used_fallback=True,
    )
    return mock


def test_llm_service_retries_on_invalid_json_then_succeeds(requests_mock):
    requests_mock.get(
        "http://localhost:11434/api/tags",
        json={"models": [{"name": "qwen2.5:3b"}]},
        status_code=200,
    )
    valid_payload = DestinationAgentOutput(
        selected_primary_destination="Goa",
        analysis_summary="Great coastal match.",
        recommendations=[
            DestinationRecommendation(
                destination_name="Goa",
                description="Coastal beaches and heritage.",
                main_attractions=["Baga Beach", "Fort Aguada"],
                estimated_travel_distance_km=560,
                estimated_travel_distance_text="~560 km",
                estimated_days=4,
                estimated_min_budget_inr=18000,
                suitability_score=90,
                reasons_for_recommendation=["Matches beach preference"],
            )
        ],
    ).model_dump()

    requests_mock.post(
        "http://localhost:11434/api/chat",
        [
            {"json": {"message": {"content": "{invalid json"}}, "status_code": 200},
            {"json": {"message": {"content": json.dumps(valid_payload)}}, "status_code": 200},
        ],
    )

    svc = OllamaLLMService(max_retries=2)
    res = svc.generate_structured(
        system_prompt="Return JSON",
        user_payload={"test": 1},
        response_model=DestinationAgentOutput,
        model="qwen2.5:3b",
    )
    assert res.success is True
    assert res.attempts == 2
    assert res.used_fallback is False
    assert res.data.selected_primary_destination == "Goa"


def test_coordinator_detects_overrun_and_reoptimizes_without_infinite_loop(tmp_path):
    db = DatabaseManager(db_path=os.path.join(tmp_path, "overrun.db"))

    mock_dest_agent = MagicMock()
    dest_rec = DestinationRecommendation(
        destination_name="Goa",
        description="Beach and heritage spot.",
        main_attractions=["Baga Beach", "Fort Aguada"],
        estimated_travel_distance_km=550,
        estimated_travel_distance_text="550 km",
        estimated_days=3,
        estimated_min_budget_inr=15000,
        suitability_score=88,
        reasons_for_recommendation=["Good fit"],
    )
    from agents.destination_agent import AgentRunResult
    from agents.budget_agent import BudgetRunResult
    from agents.itinerary_agent import ItineraryRunResult

    mock_dest_agent.run.return_value = AgentRunResult(
        output=DestinationAgentOutput(
            selected_primary_destination="Goa",
            recommendations=[dest_rec],
            analysis_summary="Goa selected.",
        ),
        attempts=1,
        duration_ms=10,
    )

    # First budget run fits within 20000, second optimized run trims further
    b1 = BudgetBreakdown(
        transportation_inr=4000,
        accommodation_inr=5000,
        food_inr=3600,
        activities_sightseeing_inr=3000,
        local_transportation_inr=1500,
        miscellaneous_inr=800,
        emergency_reserve_inr=1200,
        total_estimated_inr=19100,
        user_budget_inr=20000,
        remaining_budget_inr=900,
        per_person_inr=9550,
        within_budget=True,
        budget_utilization_pct=95.5,
        accommodation_nights=2,
        daily_activity_budget_cap_inr=1000,
        daily_food_budget_cap_inr=1200,
    )
    b2 = b1.model_copy(update={"accommodation_inr": 3500, "total_estimated_inr": 17600, "remaining_budget_inr": 2400})

    mock_budget_agent = MagicMock()
    mock_budget_agent.run.side_effect = [
        BudgetRunResult(output=BudgetAgentOutput(destination_name="Goa", breakdown=b1), attempts=1, duration_ms=10),
        BudgetRunResult(output=BudgetAgentOutput(destination_name="Goa", breakdown=b2, optimization_applied=True), attempts=1, duration_ms=10),
    ]

    # First itinerary run overshoots budget (fixed 11000 + 3*4500 = 24500 > 20000), second run fits!
    overrun_days = [
        DayItinerary(day_number=i + 1, date=f"2026-12-2{i}", theme="Busy", transportation_requirements="Cab", estimated_activity_cost_inr=2500, daily_food_cost_inr=1200, daily_local_transport_cost_inr=800, daily_expenditure_inr=4500)
        for i in range(3)
    ]
    fitted_days = [
        DayItinerary(day_number=i + 1, date=f"2026-12-2{i}", theme="Balanced", transportation_requirements="Scooter", estimated_activity_cost_inr=800, daily_food_cost_inr=1000, daily_local_transport_cost_inr=400, daily_expenditure_inr=2200)
        for i in range(3)
    ]
    mock_itin_agent = MagicMock()
    mock_itin_agent.run.side_effect = [
        ItineraryRunResult(output=ItineraryAgentOutput(destination_name="Goa", days=overrun_days, total_itinerary_variable_cost_inr=13500), attempts=1, duration_ms=10),
        ItineraryRunResult(output=ItineraryAgentOutput(destination_name="Goa", days=fitted_days, total_itinerary_variable_cost_inr=6600), attempts=1, duration_ms=10),
    ]

    coord = TravelCoordinator(
        db=db,
        llm_service=_offline_llm(),
        destination_agent=mock_dest_agent,
        budget_agent=mock_budget_agent,
        itinerary_agent=mock_itin_agent,
    )
    req = UserTravelRequest(
        starting_location="Hyderabad",
        destination_preference="Goa",
        budget_inr=20000,
        num_travelers=2,
        duration_days=3,
        start_date="2026-12-20",
    )
    report = coord.run(req)
    assert mock_budget_agent.run.call_count == 2
    assert mock_itin_agent.run.call_count == 2
    assert any("overrun" in w.lower() for w in report.warnings)


def test_flask_api_validation_workflow_pages_and_pdf(tmp_path):
    db_file = os.path.join(tmp_path, "api_test.db")
    app = create_app(db_path=db_file, llm_service=_offline_llm())
    client = app.test_client()

    # 1. Health endpoint
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.get_json()["database"] == "connected"

    # 2. Invalid input rejected with 400
    bad = client.post(
        "/api/plan",
        json={
            "starting_location": "",
            "destination_preference": "Goa",
            "budget_inr": 100,
            "num_travelers": 0,
            "duration_days": 4,
            "start_date": "not-a-date",
        },
    )
    assert bad.status_code == 400

    # 3. Valid synchronous plan creation
    good = client.post(
        "/api/plan?sync=1",
        json={
            "starting_location": "Hyderabad",
            "destination_preference": "Goa",
            "budget_inr": 25000,
            "num_travelers": 2,
            "duration_days": 4,
            "start_date": "2026-12-20",
            "travel_style": "Budget",
            "preferred_transportation": "Train",
            "accommodation_preference": "Budget Hotel / Homestay",
            "interests": ["Beaches", "Heritage"],
        },
    )
    assert good.status_code == 200
    plan_id = good.get_json()["plan_id"]

    # 4. Verify all UI routes return 200
    for route in [
        "/",
        "/planner",
        f"/dashboard/{plan_id}",
        f"/destinations/{plan_id}",
        f"/budget/{plan_id}",
        f"/itinerary/{plan_id}",
        f"/report/{plan_id}",
        "/plans",
    ]:
        resp = client.get(route)
        assert resp.status_code == 200, f"Route {route} failed with {resp.status_code}"

    # 5. Verify PDF export endpoint
    pdf_resp = client.get(f"/api/plan/{plan_id}/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.mimetype == "application/pdf"
    assert pdf_resp.data.startswith(b"%PDF")

    # 6. Verify destination regeneration endpoint
    regen = client.post(
        f"/api/plan/{plan_id}/regenerate?sync=1",
        json={"selected_destination": "Pondicherry"},
    )
    assert regen.status_code == 200
    new_pid = regen.get_json()["plan_id"]
    assert new_pid != plan_id
    assert regen.get_json()["report"]["selected_destination"]["destination_name"] == "Pondicherry"

    # 7. Delete plan endpoint
    del_resp = client.delete(f"/api/plan/{new_pid}")
    assert del_resp.status_code == 200
    assert client.get(f"/api/plan/{new_pid}").status_code == 404
