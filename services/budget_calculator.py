"""Deterministic budget validation, reconciliation, and overrun detection."""

from typing import Dict, List, Tuple

from models.schemas import (
    BudgetAgentOutput,
    BudgetAlternative,
    BudgetBreakdown,
    DestinationRecommendation,
    ItineraryAgentOutput,
    UserTravelRequest,
)


STYLE_MULTIPLIERS: Dict[str, float] = {
    "Budget": 0.72,
    "Standard": 1.0,
    "Adventure": 0.95,
    "Family": 1.15,
    "Luxury": 1.85,
}


class BudgetCalculator:
    """Ensures mathematical consistency and provides INR cost baselines."""

    @staticmethod
    def reconcile_breakdown(
        raw: BudgetBreakdown,
        user_budget_inr: float,
        num_travelers: int,
        duration_days: int,
    ) -> BudgetBreakdown:
        """Recompute exact sums, per-person cost, remaining budget, and flags."""
        total = round(
            raw.transportation_inr
            + raw.accommodation_inr
            + raw.food_inr
            + raw.activities_sightseeing_inr
            + raw.local_transportation_inr
            + raw.miscellaneous_inr
            + raw.emergency_reserve_inr,
            2,
        )
        remaining = round(user_budget_inr - total, 2)
        per_person = round(total / max(1, num_travelers), 2)
        utilization = round((total / max(1.0, user_budget_inr)) * 100.0, 1)
        nights = raw.accommodation_nights if raw.accommodation_nights > 0 else max(1, duration_days - 1)
        daily_act_cap = round(raw.activities_sightseeing_inr / max(1, duration_days), 2)
        daily_food_cap = round(raw.food_inr / max(1, duration_days), 2)

        return BudgetBreakdown(
            transportation_inr=round(raw.transportation_inr, 2),
            accommodation_inr=round(raw.accommodation_inr, 2),
            food_inr=round(raw.food_inr, 2),
            activities_sightseeing_inr=round(raw.activities_sightseeing_inr, 2),
            local_transportation_inr=round(raw.local_transportation_inr, 2),
            miscellaneous_inr=round(raw.miscellaneous_inr, 2),
            emergency_reserve_inr=round(raw.emergency_reserve_inr, 2),
            total_estimated_inr=total,
            user_budget_inr=round(user_budget_inr, 2),
            remaining_budget_inr=remaining,
            per_person_inr=per_person,
            within_budget=total <= user_budget_inr,
            budget_utilization_pct=utilization,
            accommodation_nights=nights,
            daily_activity_budget_cap_inr=daily_act_cap,
            daily_food_budget_cap_inr=daily_food_cap,
            price_label="AI Estimate (Unverified — verify live fares & hotel tariffs before booking)",
        )

    @staticmethod
    def estimate_baseline_breakdown(
        req: UserTravelRequest,
        destination: DestinationRecommendation,
        optimize_for_budget: bool = False,
    ) -> Tuple[BudgetBreakdown, List[BudgetAlternative], List[str]]:
        """Compute a realistic INR baseline breakdown scaled to distance, style, and group size."""
        n = req.num_travelers
        days = req.duration_days
        nights = max(1, days - 1)
        dist = max(80.0, destination.estimated_travel_distance_km)
        style_mult = STYLE_MULTIPLIERS.get(req.travel_style, 1.0)
        if optimize_for_budget:
            style_mult = min(style_mult, 0.78)

        # Intercity round-trip transport per person based on preferred mode & distance
        pref_t = req.preferred_transportation.lower()
        if "flight" in pref_t and not optimize_for_budget:
            per_person_rt = max(4500.0, min(14000.0, dist * 7.5))
        elif "car" in pref_t or "drive" in pref_t:
            # Shared vehicle fuel + tolls for the group
            per_person_rt = (dist * 2.0 * 11.0) / max(1, n)
        elif "bus" in pref_t:
            per_person_rt = max(700.0, dist * 2.2 * 1.1)
        else:
            # Train / Flexible default: economical sleeper/3AC or regional bus
            rate = 1.45 if optimize_for_budget or req.travel_style == "Budget" else 2.25
            per_person_rt = max(800.0, dist * 2.0 * rate)

        transportation_inr = round(per_person_rt * n, 2)

        # Accommodation: rooms needed (~2 travelers per room)
        rooms = max(1, (n + 1) // 2)
        pref_a = req.accommodation_preference.lower()
        if "hostel" in pref_a or "dorm" in pref_a:
            nightly_unit = 650.0 * n / rooms
        elif "resort" in pref_a or "luxury" in pref_a or req.travel_style == "Luxury":
            nightly_unit = 4200.0
        elif "3-star" in pref_a or req.travel_style == "Standard":
            nightly_unit = 2200.0
        else:
            nightly_unit = 1400.0

        if optimize_for_budget:
            nightly_unit = min(nightly_unit, 1250.0)
        else:
            nightly_unit = nightly_unit * min(1.5, max(0.75, style_mult))

        accommodation_inr = round(rooms * nights * nightly_unit, 2)

        # Food, activities, local transport
        food_per_person_day = 550.0 * (0.75 if optimize_for_budget else style_mult)
        food_inr = round(max(350.0 * n * days, food_per_person_day * n * days), 2)

        act_per_person_day = 450.0 * (0.65 if optimize_for_budget else style_mult)
        activities_inr = round(max(200.0 * n * days, act_per_person_day * n * days), 2)

        local_per_day = 450.0 if optimize_for_budget else (650.0 * min(1.4, style_mult))
        local_transport_inr = round(local_per_day * days * max(1, rooms), 2)

        subtotal = (
            transportation_inr
            + accommodation_inr
            + food_inr
            + activities_inr
            + local_transport_inr
        )
        misc_inr = round(subtotal * 0.05, 2)
        emergency_inr = round(max(800.0, min(req.budget_inr * 0.08, subtotal * 0.08)), 2)

        total = subtotal + misc_inr + emergency_inr

        # If optimize_for_budget is active and still slightly over user budget, proportionally trim flexible categories
        notes: List[str] = [
            f"Calculated for {n} traveler(s), {days} day(s) / {nights} night(s) across ~{int(dist)} km one-way."
        ]
        if optimize_for_budget and total > req.budget_inr:
            fixed_floor = round(transportation_inr * 0.8 + accommodation_inr * 0.75 + emergency_inr, 2)
            target_total = round(req.budget_inr * 0.96, 2)
            if target_total > fixed_floor * 0.7:
                scale = target_total / max(1.0, total)
                transportation_inr = round(transportation_inr * max(0.72, scale), 2)
                accommodation_inr = round(accommodation_inr * max(0.68, scale), 2)
                food_inr = round(food_inr * max(0.72, scale), 2)
                activities_inr = round(activities_inr * max(0.60, scale), 2)
                local_transport_inr = round(local_transport_inr * max(0.70, scale), 2)
                misc_inr = round(misc_inr * max(0.60, scale), 2)
                emergency_inr = round(max(500.0, emergency_inr * max(0.75, scale)), 2)
                notes.append(
                    "Applied automated cost optimization: prioritized economical trains/buses, homestays/hostels, and free/low-entry sightseeing."
                )

        raw = BudgetBreakdown(
            transportation_inr=transportation_inr,
            accommodation_inr=accommodation_inr,
            food_inr=food_inr,
            activities_sightseeing_inr=activities_inr,
            local_transportation_inr=local_transport_inr,
            miscellaneous_inr=misc_inr,
            emergency_reserve_inr=emergency_inr,
            total_estimated_inr=0.0,
            user_budget_inr=req.budget_inr,
            remaining_budget_inr=0.0,
            per_person_inr=0.0,
            within_budget=True,
            budget_utilization_pct=0.0,
            accommodation_nights=nights,
            daily_activity_budget_cap_inr=0.0,
            daily_food_budget_cap_inr=0.0,
        )
        reconciled = BudgetCalculator.reconcile_breakdown(raw, req.budget_inr, n, days)

        alternatives = [
            BudgetAlternative(
                category="Intercity Transport",
                standard_option=f"3AC Train / Express Flight ({req.preferred_transportation})",
                standard_cost_inr=round(transportation_inr * 1.35, 2),
                economical_option="Sleeper Train / Overnight Volvo Bus",
                economical_cost_inr=round(transportation_inr * 0.85, 2),
                potential_savings_inr=round(transportation_inr * 0.50, 2),
            ),
            BudgetAlternative(
                category="Accommodation",
                standard_option="3-Star Hotel / Boutique Resort",
                standard_cost_inr=round(accommodation_inr * 1.45, 2),
                economical_option="Verified Homestay / Hostel Private Room",
                economical_cost_inr=round(accommodation_inr * 0.80, 2),
                potential_savings_inr=round(accommodation_inr * 0.65, 2),
            ),
            BudgetAlternative(
                category="Local Mobility & Dining",
                standard_option="Private Cab + Sit-down Tourist Restaurants",
                standard_cost_inr=round((local_transport_inr + food_inr) * 1.4, 2),
                economical_option="Rented Two-Wheelers / Public Buses + Local Eateries",
                economical_cost_inr=round((local_transport_inr + food_inr) * 0.82, 2),
                potential_savings_inr=round((local_transport_inr + food_inr) * 0.58, 2),
            ),
        ]

        return reconciled, alternatives, notes

    @staticmethod
    def check_itinerary_overrun(
        budget_output: BudgetAgentOutput,
        itinerary_output: ItineraryAgentOutput,
        user_budget_inr: float,
    ) -> Tuple[bool, float, float]:
        """
        Verify whether fixed trip costs (intercity transport + stay + misc + reserve)
        plus actual itinerary daily costs exceed user_budget_inr.
        Returns: (is_overrun, projected_total_inr, overrun_amount_inr)
        """
        b = budget_output.breakdown
        fixed_costs = (
            b.transportation_inr
            + b.accommodation_inr
            + b.miscellaneous_inr
            + b.emergency_reserve_inr
        )
        variable_itinerary_costs = sum(d.daily_expenditure_inr for d in itinerary_output.days)
        projected_total = round(fixed_costs + variable_itinerary_costs, 2)
        overrun = round(max(0.0, projected_total - user_budget_inr), 2)
        return projected_total > user_budget_inr, projected_total, overrun
