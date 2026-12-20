"""Agent 2: Budget Agent — AI Travel Financial Planning Specialist."""

from dataclasses import dataclass
from typing import Optional

from agents.agent_prompts import BUDGET_AGENT_SYSTEM_PROMPT
from models.schemas import (
    BudgetAgentOutput,
    DestinationRecommendation,
    UserTravelRequest,
)
from services.budget_calculator import BudgetCalculator
from services.llm_service import OllamaLLMService


@dataclass
class BudgetRunResult:
    """Wrapper returning BudgetAgentOutput plus execution metadata."""

    output: BudgetAgentOutput
    attempts: int
    duration_ms: int
    error: str = ""


class BudgetAgent:
    """Agent 2: Estimates, validates, and optimizes INR travel expenses."""

    def __init__(self, llm_service: Optional[OllamaLLMService] = None) -> None:
        self.llm = llm_service or OllamaLLMService()

    def run(
        self,
        req: UserTravelRequest,
        destination: DestinationRecommendation,
        optimize_for_budget: bool = False,
        optimization_feedback: str = "",
    ) -> BudgetRunResult:
        """Analyze travel budget and return reconciled group & per-person breakdown."""
        payload = {
            "starting_location": req.starting_location,
            "destination_name": destination.destination_name,
            "state_or_region": destination.state_or_region,
            "estimated_travel_distance_km": destination.estimated_travel_distance_km,
            "user_budget_inr": req.budget_inr,
            "num_travelers": req.num_travelers,
            "duration_days": req.duration_days,
            "accommodation_nights": max(1, req.duration_days - 1),
            "travel_style": req.travel_style,
            "preferred_transportation": req.preferred_transportation,
            "accommodation_preference": req.accommodation_preference,
            "interests": req.interests,
            "optimize_for_budget": optimize_for_budget,
            "optimization_feedback": optimization_feedback,
        }

        llm_res = self.llm.generate_structured(
            system_prompt=BUDGET_AGENT_SYSTEM_PROMPT,
            user_payload=payload,
            response_model=BudgetAgentOutput,
            model=req.llm_model,
        )

        if llm_res.success and isinstance(llm_res.data, BudgetAgentOutput):
            output = llm_res.data
            output.destination_name = destination.destination_name
            output.used_fallback = False
            output.model_used = llm_res.model_used
            output.optimization_applied = optimize_for_budget or output.optimization_applied
            output.breakdown = BudgetCalculator.reconcile_breakdown(
                output.breakdown,
                user_budget_inr=req.budget_inr,
                num_travelers=req.num_travelers,
                duration_days=req.duration_days,
            )

            # If optimization was explicitly requested by Coordinator and LLM still overshot,
            # enforce deterministic budget-compliant optimization while keeping LLM alternatives.
            if optimize_for_budget and not output.breakdown.within_budget:
                opt_breakdown, opt_alts, opt_notes = BudgetCalculator.estimate_baseline_breakdown(
                    req=req, destination=destination, optimize_for_budget=True
                )
                output.breakdown = opt_breakdown
                if not output.expensive_vs_economical_alternatives:
                    output.expensive_vs_economical_alternatives = opt_alts
                output.optimization_notes.extend(opt_notes)
                output.optimization_notes.append(
                    "Coordinator guardrail trimmed flexible categories to prevent budget overrun."
                )
                output.optimization_applied = True

            return BudgetRunResult(
                output=output,
                attempts=llm_res.attempts,
                duration_ms=llm_res.duration_ms,
                error="",
            )

        # Graceful fallback when Ollama is offline or fails validation
        breakdown, alternatives, notes = BudgetCalculator.estimate_baseline_breakdown(
            req=req, destination=destination, optimize_for_budget=optimize_for_budget
        )
        if optimization_feedback:
            notes.append(f"Optimization trigger: {optimization_feedback}")

        fallback_output = BudgetAgentOutput(
            agent_name="Budget Agent",
            destination_name=destination.destination_name,
            breakdown=breakdown,
            expensive_vs_economical_alternatives=alternatives,
            optimization_notes=notes,
            optimization_applied=optimize_for_budget,
            used_fallback=True,
            model_used=f"{req.llm_model} (fallback)",
        )
        return BudgetRunResult(
            output=fallback_output,
            attempts=max(1, llm_res.attempts),
            duration_ms=llm_res.duration_ms,
            error=llm_res.error,
        )
