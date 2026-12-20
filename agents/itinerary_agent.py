"""Agent 3: Itinerary Agent — Professional Travel Itinerary Planner."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List, Optional

from agents.agent_prompts import ITINERARY_AGENT_SYSTEM_PROMPT
from models.schemas import (
    ActivitySlot,
    BudgetAgentOutput,
    DayItinerary,
    DestinationRecommendation,
    ItineraryAgentOutput,
    MealSuggestion,
    UserTravelRequest,
)
from services.llm_service import OllamaLLMService


@dataclass
class ItineraryRunResult:
    """Wrapper returning ItineraryAgentOutput plus execution metadata."""

    output: ItineraryAgentOutput
    attempts: int
    duration_ms: int
    error: str = ""


class ItineraryAgent:
    """Agent 3: Builds a realistic, budget-respecting day-by-day travel schedule."""

    def __init__(self, llm_service: Optional[OllamaLLMService] = None) -> None:
        self.llm = llm_service or OllamaLLMService()

    def run(
        self,
        req: UserTravelRequest,
        destination: DestinationRecommendation,
        budget_output: BudgetAgentOutput,
        adjustment_feedback: str = "",
    ) -> ItineraryRunResult:
        """Generate a day-by-day itinerary aligned with Destination and Budget agents."""
        b = budget_output.breakdown
        payload = {
            "starting_location": req.starting_location,
            "destination_name": destination.destination_name,
            "state_or_region": destination.state_or_region,
            "start_date": req.start_date,
            "duration_days": req.duration_days,
            "num_travelers": req.num_travelers,
            "travel_style": req.travel_style,
            "preferred_transportation": req.preferred_transportation,
            "interests": req.interests,
            "main_attractions": destination.main_attractions,
            "hidden_gems": destination.hidden_gems,
            "recommended_activities": destination.recommended_activities,
            "seasonal_weather_note": destination.seasonal_weather_note,
            "budget_constraints": {
                "daily_activity_budget_cap_inr": b.daily_activity_budget_cap_inr,
                "daily_food_budget_cap_inr": b.daily_food_budget_cap_inr,
                "total_local_transportation_inr": b.local_transportation_inr,
                "within_budget": b.within_budget,
                "remaining_budget_inr": b.remaining_budget_inr,
            },
            "adjustment_feedback": adjustment_feedback,
        }

        llm_res = self.llm.generate_structured(
            system_prompt=ITINERARY_AGENT_SYSTEM_PROMPT,
            user_payload=payload,
            response_model=ItineraryAgentOutput,
            model=req.llm_model,
        )

        if llm_res.success and isinstance(llm_res.data, ItineraryAgentOutput):
            output = self._normalize_itinerary(
                llm_res.data, req, destination, budget_output
            )
            output.used_fallback = False
            output.model_used = llm_res.model_used
            return ItineraryRunResult(
                output=output,
                attempts=llm_res.attempts,
                duration_ms=llm_res.duration_ms,
                error="",
            )

        fallback_output = self._fallback_itinerary(
            req=req,
            destination=destination,
            budget_output=budget_output,
            adjustment_feedback=adjustment_feedback,
        )
        return ItineraryRunResult(
            output=fallback_output,
            attempts=max(1, llm_res.attempts),
            duration_ms=llm_res.duration_ms,
            error=llm_res.error,
        )

    @staticmethod
    def _compute_dates(start_date_str: str, duration_days: int) -> List[str]:
        base = datetime.strptime(start_date_str, "%Y-%m-%d").date()
        return [(base + timedelta(days=i)).isoformat() for i in range(duration_days)]

    def _normalize_itinerary(
        self,
        output: ItineraryAgentOutput,
        req: UserTravelRequest,
        destination: DestinationRecommendation,
        budget_output: BudgetAgentOutput,
    ) -> ItineraryAgentOutput:
        """Ensure exact day count, sequential dates, and consistent expenditure sums."""
        expected_dates = self._compute_dates(req.start_date, req.duration_days)
        days = list(output.days)

        if len(days) != req.duration_days:
            fallback = self._fallback_itinerary(req, destination, budget_output)
            if len(days) < req.duration_days:
                for idx in range(len(days), req.duration_days):
                    days.append(fallback.days[idx])
            else:
                days = days[: req.duration_days]

        for idx, day in enumerate(days):
            day.day_number = idx + 1
            day.date = expected_dates[idx]
            day.daily_expenditure_inr = round(
                day.estimated_activity_cost_inr
                + day.daily_food_cost_inr
                + day.daily_local_transport_cost_inr,
                2,
            )

        output.destination_name = destination.destination_name
        output.days = days
        output.total_itinerary_variable_cost_inr = round(
            sum(d.daily_expenditure_inr for d in days), 2
        )
        return output

    def _fallback_itinerary(
        self,
        req: UserTravelRequest,
        destination: DestinationRecommendation,
        budget_output: BudgetAgentOutput,
        adjustment_feedback: str = "",
    ) -> ItineraryAgentOutput:
        """Construct a geographically paced, budget-capped fallback itinerary."""
        dates = self._compute_dates(req.start_date, req.duration_days)
        b = budget_output.breakdown
        n_days = req.duration_days

        per_day_act = round(b.activities_sightseeing_inr / max(1, n_days), 2)
        per_day_food = round(b.food_inr / max(1, n_days), 2)
        per_day_local = round(b.local_transportation_inr / max(1, n_days), 2)

        attractions = list(destination.main_attractions) or [f"{destination.destination_name} Heritage Core"]
        gems = list(destination.hidden_gems) or [f"{destination.destination_name} Scenic Overlook"]
        activities = list(destination.recommended_activities) or ["Local sightseeing & market walk"]

        # Pool of unique stops distributed cleanly across days
        stop_pool = attractions + gems
        stop_idx = 0

        def next_stop() -> str:
            nonlocal stop_idx
            item = stop_pool[stop_idx % len(stop_pool)]
            stop_idx += 1
            return item

        days: List[DayItinerary] = []
        for idx, dt in enumerate(dates):
            day_num = idx + 1
            is_first = day_num == 1
            is_last = day_num == n_days and n_days > 1

            # Allocate slightly lower activity cost on arrival/departure days, higher on full middle days
            if n_days == 1:
                act_cost = per_day_act
            elif is_first or is_last:
                act_cost = round(per_day_act * 0.75, 2)
            else:
                # Re-balance middle days so sum stays close to total budget
                act_cost = round(per_day_act * (1.0 + 0.5 / max(1, n_days - 2)), 2)

            act_cost = min(act_cost, round(b.activities_sightseeing_inr / max(1, n_days) * 1.15, 2))
            food_cost = per_day_food
            local_cost = per_day_local

            b_cost = round(food_cost * 0.22, 2)
            l_cost = round(food_cost * 0.36, 2)
            d_cost = round(food_cost - b_cost - l_cost, 2)

            spot_a = next_stop()
            spot_b = next_stop()
            spot_c = next_stop()

            if is_first:
                theme = f"Arrival in {destination.destination_name} & Local Orientation"
                morning = [
                    ActivitySlot(
                        time_range="07:30 AM - 12:00 PM",
                        title=f"Transit from {req.starting_location} & Check-in",
                        description=(
                            f"Arrive in {destination.destination_name} via {req.preferred_transportation}, "
                            f"check into your {req.accommodation_preference.lower()}, and freshen up."
                        ),
                        location=f"{destination.destination_name} Central Hub",
                        estimated_cost_inr=0.0,
                        travel_time_minutes=30,
                    )
                ]
                afternoon = [
                    ActivitySlot(
                        time_range="02:00 PM - 04:30 PM",
                        title=f"Explore {spot_a}",
                        description=f"Unhurried first-day visit to {spot_a} with scenic photography and orientation.",
                        location=spot_a,
                        estimated_cost_inr=round(act_cost * 0.6, 2),
                        travel_time_minutes=25,
                    )
                ]
                evening = [
                    ActivitySlot(
                        time_range="05:30 PM - 08:00 PM",
                        title=f"Sunset & Evening Stroll at {spot_b}",
                        description=f"Enjoy sunset views and local street life around {spot_b}.",
                        location=spot_b,
                        estimated_cost_inr=round(act_cost * 0.4, 2),
                        travel_time_minutes=20,
                    )
                ]
                places = [spot_a, spot_b]
                transport_req = f"Intercity arrival via {req.preferred_transportation} + local auto/cab or rented scooter transfer."
            elif is_last:
                theme = f"Hidden Gems, Souvenirs & Return to {req.starting_location}"
                morning = [
                    ActivitySlot(
                        time_range="08:00 AM - 11:00 AM",
                        title=f"Morning Visit to {spot_a}",
                        description=f"Beat the crowds with an early morning stop at {spot_a} before hotel checkout.",
                        location=spot_a,
                        estimated_cost_inr=round(act_cost * 0.65, 2),
                        travel_time_minutes=20,
                    )
                ]
                afternoon = [
                    ActivitySlot(
                        time_range="12:30 PM - 03:00 PM",
                        title="Local Crafts & Souvenir Market",
                        description=f"Pick up regional specialties and enjoy a relaxed farewell lunch near {spot_b}.",
                        location=f"{destination.destination_name} Main Market",
                        estimated_cost_inr=round(act_cost * 0.35, 2),
                        travel_time_minutes=15,
                    )
                ]
                evening = [
                    ActivitySlot(
                        time_range="04:30 PM - 09:00 PM",
                        title=f"Departure to {req.starting_location}",
                        description=f"Board return {req.preferred_transportation} back to {req.starting_location} with buffer time.",
                        location=f"{destination.destination_name} Transit Terminal",
                        estimated_cost_inr=0.0,
                        travel_time_minutes=35,
                    )
                ]
                places = [spot_a, f"{destination.destination_name} Main Market"]
                transport_req = f"Local cab to transit terminal + return {req.preferred_transportation} to {req.starting_location}."
            else:
                act_hint = activities[(day_num - 1) % len(activities)]
                theme = f"Full-Day Discovery: {spot_a} & {spot_b}"
                morning = [
                    ActivitySlot(
                        time_range="08:30 AM - 12:00 PM",
                        title=f"Morning Highlight: {spot_a}",
                        description=f"Focused morning exploration of {spot_a} during pleasant early hours.",
                        location=spot_a,
                        estimated_cost_inr=round(act_cost * 0.45, 2),
                        travel_time_minutes=25,
                    )
                ]
                afternoon = [
                    ActivitySlot(
                        time_range="02:00 PM - 04:45 PM",
                        title=f"{spot_b} & {act_hint}",
                        description=f"Visit nearby {spot_b} clustered in the same zone, incorporating {act_hint.lower()}.",
                        location=spot_b,
                        estimated_cost_inr=round(act_cost * 0.35, 2),
                        travel_time_minutes=20,
                    )
                ]
                evening = [
                    ActivitySlot(
                        time_range="05:30 PM - 08:15 PM",
                        title=f"Evening at {spot_c}",
                        description=f"Unwind at {spot_c} with local tea/snacks and evening cultural vibe.",
                        location=spot_c,
                        estimated_cost_inr=round(act_cost * 0.20, 2),
                        travel_time_minutes=20,
                    )
                ]
                places = [spot_a, spot_b, spot_c]
                transport_req = "Point-to-point local auto/cab, public transit, or pre-rented day vehicle clustered by zone."

            meals = [
                MealSuggestion(
                    meal_type="Breakfast",
                    suggestion=f"Regional breakfast platter & filter coffee / chai ({req.travel_style} budget)",
                    area_or_spot=f"Near stay in {destination.destination_name}",
                    estimated_cost_inr=b_cost,
                ),
                MealSuggestion(
                    meal_type="Lunch",
                    suggestion=f"Authentic local thali or regional specialty meal for {req.num_travelers}",
                    area_or_spot=f"Near {spot_a}",
                    estimated_cost_inr=l_cost,
                ),
                MealSuggestion(
                    meal_type="Dinner",
                    suggestion="Balanced local dinner at a well-reviewed family eatery",
                    area_or_spot=f"Near {spot_b if is_first else spot_c}",
                    estimated_cost_inr=d_cost,
                ),
            ]

            daily_total = round(act_cost + food_cost + local_cost, 2)
            days.append(
                DayItinerary(
                    day_number=day_num,
                    date=dt,
                    theme=theme,
                    morning_activities=morning,
                    afternoon_activities=afternoon,
                    evening_activities=evening,
                    places_to_visit=places,
                    food_suggestions=meals,
                    transportation_requirements=transport_req,
                    rest_and_flex_time="12:30 PM - 02:00 PM lunch + midday rest; 30-min evening buffer.",
                    estimated_activity_cost_inr=act_cost,
                    daily_food_cost_inr=food_cost,
                    daily_local_transport_cost_inr=local_cost,
                    daily_expenditure_inr=daily_total,
                )
            )

        total_var = round(sum(d.daily_expenditure_inr for d in days), 2)
        notes = (
            f"Geographically clustered {n_days}-day schedule for {destination.destination_name} "
            f"calibrated to daily caps (Activity ~₹{int(b.daily_activity_budget_cap_inr)}/day, Food ~₹{int(b.daily_food_budget_cap_inr)}/day)."
        )
        if adjustment_feedback:
            notes += f" Adjusted per coordinator feedback: {adjustment_feedback}"

        return ItineraryAgentOutput(
            agent_name="Itinerary Agent",
            destination_name=destination.destination_name,
            days=days,
            total_itinerary_variable_cost_inr=total_var,
            travel_tips=[
                f"Book intercity {req.preferred_transportation} tickets early to lock in economical fares.",
                "Keep digital + offline copies of ID proofs and accommodation booking confirmations.",
                "Carry a reusable water bottle, light first-aid kit, and ₹1,000-₹2,000 in small cash denominations.",
                "Start outdoor sightseeing before 9:00 AM to avoid midday heat and peak crowds.",
            ],
            packing_suggestions=[
                "Comfortable walking shoes & breathable layered clothing",
                "Power bank, universal adapter, and rain/sun protection",
                "Personal medications & offline downloaded maps",
            ],
            schedule_notes=notes,
            used_fallback=True,
            model_used=f"{req.llm_model} (fallback)",
        )
