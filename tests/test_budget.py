"""Tests for BudgetCalculator and overrun detection logic."""

from models.schemas import (
    BudgetAgentOutput,
    BudgetBreakdown,
    DayItinerary,
    DestinationRecommendation,
    ItineraryAgentOutput,
    UserTravelRequest,
)
from services.budget_calculator import BudgetCalculator


def test_budget_reconcile_exact_math():
    raw = BudgetBreakdown(
        transportation_inr=4000,
        accommodation_inr=6000,
        food_inr=3600,
        activities_sightseeing_inr=2000,
        local_transportation_inr=1500,
        miscellaneous_inr=800,
        emergency_reserve_inr=1500,
        total_estimated_inr=99999,  # intentionally wrong to verify reconciliation
        user_budget_inr=25000,
        remaining_budget_inr=0,
        per_person_inr=0,
        within_budget=False,
        budget_utilization_pct=0,
        accommodation_nights=3,
        daily_activity_budget_cap_inr=0,
        daily_food_budget_cap_inr=0,
    )
    reconciled = BudgetCalculator.reconcile_breakdown(raw, 25000, 2, 4)
    assert reconciled.total_estimated_inr == 19400.0
    assert reconciled.remaining_budget_inr == 5600.0
    assert reconciled.per_person_inr == 9700.0
    assert reconciled.within_budget is True
    assert reconciled.daily_activity_budget_cap_inr == 500.0
    assert reconciled.daily_food_budget_cap_inr == 900.0


def test_itinerary_overrun_detection():
    req = UserTravelRequest(
        starting_location="Hyderabad",
        destination_preference="Goa",
        budget_inr=20000,
        num_travelers=2,
        duration_days=3,
        start_date="2026-12-20",
    )
    dest = DestinationRecommendation(
        destination_name="Goa",
        description="Coastal destination.",
        main_attractions=["Baga Beach"],
        estimated_travel_distance_km=600,
        estimated_travel_distance_text="600 km",
        estimated_days=3,
        estimated_min_budget_inr=16000,
        suitability_score=90,
        reasons_for_recommendation=["Beaches"],
    )
    breakdown, alts, notes = BudgetCalculator.estimate_baseline_breakdown(req, dest)
    budget_out = BudgetAgentOutput(
        destination_name="Goa",
        breakdown=breakdown,
        expensive_vs_economical_alternatives=alts,
        optimization_notes=notes,
    )
    # Create an expensive itinerary that forces an overrun
    expensive_days = [
        DayItinerary(
            day_number=i + 1,
            date=f"2026-12-2{i}",
            theme="Luxury Day",
            transportation_requirements="Private SUV",
            estimated_activity_cost_inr=4500,
            daily_food_cost_inr=3000,
            daily_local_transport_cost_inr=1500,
            daily_expenditure_inr=9000,
        )
        for i in range(3)
    ]
    itin_out = ItineraryAgentOutput(
        destination_name="Goa",
        days=expensive_days,
        total_itinerary_variable_cost_inr=27000,
    )
    is_overrun, projected, overrun_amt = BudgetCalculator.check_itinerary_overrun(
        budget_out, itin_out, req.budget_inr
    )
    assert is_overrun is True
    assert projected > req.budget_inr
    assert overrun_amt > 0
