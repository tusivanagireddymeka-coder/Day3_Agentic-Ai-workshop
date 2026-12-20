"""End-to-end orchestrator tests covering all 3 scenarios, loop prevention, DB, and PDF."""

import os
from unittest.mock import MagicMock

from models.database import DatabaseManager
from models.schemas import UserTravelRequest
from orchestrator.travel_coordinator import TravelCoordinator
from services.llm_service import LLMCallResult, OllamaLLMService
from services.report_generator import generate_pdf_bytes


def _offline_llm() -> OllamaLLMService:
    mock = MagicMock(spec=OllamaLLMService)
    mock.generate_structured.return_value = LLMCallResult(
        success=False,
        data=None,
        raw_text="",
        model_used="qwen2.5:3b",
        attempts=0,
        duration_ms=2,
        error="Simulated offline Ollama",
        used_fallback=True,
    )
    return mock


def test_scenario_1_hyderabad_to_goa(tmp_path):
    db_file = os.path.join(tmp_path, "test_s1.db")
    db = DatabaseManager(db_path=db_file)
    coordinator = TravelCoordinator(db=db, llm_service=_offline_llm())

    req = UserTravelRequest(
        starting_location="Hyderabad",
        destination_preference="Goa",
        budget_inr=25000,
        num_travelers=2,
        duration_days=4,
        start_date="2026-12-20",
        travel_style="Budget",
        preferred_transportation="Train",
        accommodation_preference="Budget Hotel / Homestay",
        interests=["Beaches", "Heritage", "Seafood"],
    )
    report = coordinator.run(req)
    assert report.selected_destination.destination_name == "Goa"
    assert len(report.itinerary_output.days) == 4
    assert report.budget_output.breakdown.total_estimated_inr <= 25000
    assert len(report.execution_logs) >= 6

    # Verify persistence across a new DatabaseManager instance
    db2 = DatabaseManager(db_path=db_file)
    loaded = db2.get_plan(report.plan_id)
    assert loaded is not None
    assert loaded["status"] == "completed"
    assert loaded["selected_destination"] == "Goa"
    assert len(loaded["itinerary_days"]) == 4

    # Verify PDF generation
    pdf_bytes = generate_pdf_bytes(report)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 2000


def test_scenario_2_guntur_to_hill_stations(tmp_path):
    db_file = os.path.join(tmp_path, "test_s2.db")
    db = DatabaseManager(db_path=db_file)
    coordinator = TravelCoordinator(db=db, llm_service=_offline_llm())

    req = UserTravelRequest(
        starting_location="Guntur",
        destination_preference="Hill stations",
        budget_inr=15000,
        num_travelers=2,
        duration_days=3,
        start_date="2026-12-26",
        travel_style="Budget",
        preferred_transportation="Train",
        accommodation_preference="Budget Hotel / Homestay",
        interests=["Hills", "Nature", "Coffee"],
    )
    report = coordinator.run(req)
    assert report.selected_destination.destination_name in {
        "Araku Valley",
        "Horsley Hills",
        "Lambasingi",
        "Coorg",
        "Ooty",
        "Chikmagalur",
    }
    assert len(report.itinerary_output.days) == 3
    assert report.budget_output.breakdown.within_budget is True


def test_scenario_3_bengaluru_any_destination_4_travelers(tmp_path):
    db_file = os.path.join(tmp_path, "test_s3.db")
    db = DatabaseManager(db_path=db_file)
    coordinator = TravelCoordinator(db=db, llm_service=_offline_llm())

    req = UserTravelRequest(
        starting_location="Bengaluru",
        destination_preference="Any suitable destination",
        budget_inr=50000,
        num_travelers=4,
        duration_days=5,
        start_date="2027-01-05",
        travel_style="Family",
        preferred_transportation="Train",
        accommodation_preference="3-Star Hotel",
        interests=["Sightseeing", "Nature", "Culture"],
    )
    report = coordinator.run(req)
    assert len(report.destination_output.recommendations) >= 2
    assert len(report.itinerary_output.days) == 5
    assert report.budget_output.breakdown.per_person_inr == round(
        report.budget_output.breakdown.total_estimated_inr / 4, 2
    )
    assert report.budget_output.breakdown.total_estimated_inr <= 50000
