"""Central Travel Coordinator orchestrating Destination, Budget, and Itinerary agents."""

import time
from datetime import datetime
from typing import Callable, List, Optional

from agents.budget_agent import BudgetAgent
from agents.destination_agent import DestinationAgent
from agents.itinerary_agent import ItineraryAgent
from config import Config
from models.database import DatabaseManager
from models.schemas import (
    AgentExecutionLogEntry,
    FinalTravelReport,
    UserTravelRequest,
)
from orchestrator.state_manager import WorkflowState
from orchestrator.workflow import END, TravelStateGraph
from services.budget_calculator import BudgetCalculator
from services.llm_service import OllamaLLMService


class TravelCoordinator:
    """Coordinates multi-agent communication, validation loops, logging, and persistence."""

    def __init__(
        self,
        db: Optional[DatabaseManager] = None,
        llm_service: Optional[OllamaLLMService] = None,
        destination_agent: Optional[DestinationAgent] = None,
        budget_agent: Optional[BudgetAgent] = None,
        itinerary_agent: Optional[ItineraryAgent] = None,
    ) -> None:
        self.db = db
        self.llm = llm_service or OllamaLLMService()
        self.destination_agent = destination_agent or DestinationAgent(llm_service=self.llm)
        self.budget_agent = budget_agent or BudgetAgent(llm_service=self.llm)
        self.itinerary_agent = itinerary_agent or ItineraryAgent(llm_service=self.llm)
        self._graph = self._build_graph()

    def _build_graph(self):
        graph = TravelStateGraph()
        graph.add_node("destination_agent", self._node_destination)
        graph.add_node("budget_agent", self._node_budget)
        graph.add_node("itinerary_agent", self._node_itinerary)
        graph.add_node("finalize", self._node_finalize)

        graph.set_entry_point("destination_agent")
        graph.add_conditional_edges("destination_agent", self._route_after_destination)
        graph.add_conditional_edges("budget_agent", self._route_after_budget)
        graph.add_conditional_edges("itinerary_agent", self._route_after_itinerary)
        graph.add_edge("finalize", END)
        return graph.compile()

    def _record_progress(
        self,
        state: WorkflowState,
        stage: str,
        progress_pct: int,
        status: str = "running",
        selected_dest: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> None:
        state.current_stage = stage
        state.progress_pct = progress_pct
        state.status = status
        if self.db:
            self.db.update_plan_progress(
                plan_id=state.plan_id,
                status=status,
                current_stage=stage,
                progress_pct=progress_pct,
                selected_destination=selected_dest,
                error_message=error_message,
            )

    def _log(self, state: WorkflowState, entry: AgentExecutionLogEntry) -> None:
        state.logs.append(entry)
        if self.db:
            self.db.add_agent_log(state.plan_id, entry)

    def _node_destination(self, state: WorkflowState) -> WorkflowState:
        req = state.user_request
        attempt_no = state.destination_retry_attempts + 1
        self._record_progress(state, "destination_agent_running", 15)

        self._log(
            state,
            AgentExecutionLogEntry(
                agent_name="Destination Agent",
                stage="destination_discovery",
                status="started",
                attempt=attempt_no,
                model_used=req.llm_model,
                input_summary=(
                    f"From {req.starting_location} | Pref: {req.selected_destination_override or req.destination_preference} | "
                    f"Budget ₹{int(req.budget_inr):,} | Rejected: {state.rejected_destinations}"
                ),
            ),
        )

        res = self.destination_agent.run(
            req=req,
            rejected_destinations=state.rejected_destinations,
            feedback_reason=state.destination_feedback,
        )
        state.destination_output = res.output

        # Select primary destination (respect override if matched)
        primary_name = res.output.selected_primary_destination
        selected = next(
            (r for r in res.output.recommendations if r.destination_name.lower() == primary_name.lower()),
            res.output.recommendations[0],
        )
        state.selected_destination = selected

        if res.output.used_fallback and res.error:
            state.warnings.append(
                f"Destination Agent used local fallback engine ({res.error})."
            )

        if self.db:
            self.db.save_destinations(state.plan_id, res.output)

        self._record_progress(
            state,
            "destination_agent_completed",
            35,
            selected_dest=selected.destination_name,
        )
        self._log(
            state,
            AgentExecutionLogEntry(
                agent_name="Destination Agent",
                stage="destination_discovery",
                status="completed",
                attempt=attempt_no,
                duration_ms=res.duration_ms,
                model_used=res.output.model_used,
                used_fallback=res.output.used_fallback,
                output_summary=(
                    f"Selected '{selected.destination_name}' (score {selected.suitability_score}/100, "
                    f"~{int(selected.estimated_travel_distance_km)} km, {len(res.output.recommendations)} picks)"
                ),
                error_message=res.error,
            ),
        )
        return state

    def _route_after_destination(self, state: WorkflowState) -> str:
        """Validate destination suitability before handing off to Budget Agent."""
        selected = state.selected_destination
        req = state.user_request
        if not selected:
            return "finalize"

        has_override = bool(req.selected_destination_override)
        unsuitable_score = selected.suitability_score < Config.MIN_DESTINATION_SUITABILITY_SCORE
        grossly_over_budget = selected.estimated_min_budget_inr > (req.budget_inr * 1.65)

        if (
            (unsuitable_score or grossly_over_budget)
            and not has_override
            and state.destination_retry_attempts < Config.MAX_DESTINATION_RETRIES
        ):
            state.destination_retry_attempts += 1
            reason = (
                f"'{selected.destination_name}' failed validation "
                f"(score={selected.suitability_score}, est_min=₹{int(selected.estimated_min_budget_inr):,} vs budget ₹{int(req.budget_inr):,})."
            )
            state.rejected_destinations.append(selected.destination_name)
            state.destination_feedback = reason
            state.warnings.append(f"Coordinator requested alternative destination: {reason}")
            self._log(
                state,
                AgentExecutionLogEntry(
                    agent_name="Travel Coordinator",
                    stage="destination_validation",
                    status="retrying",
                    attempt=state.destination_retry_attempts,
                    output_summary=f"Rejected {selected.destination_name}; requesting closer/economical alternative.",
                ),
            )
            return "destination_agent"

        self._log(
            state,
            AgentExecutionLogEntry(
                agent_name="Travel Coordinator",
                stage="destination_validation",
                status="completed",
                output_summary=f"Validated '{selected.destination_name}' -> passing to Budget Agent.",
            ),
        )
        return "budget_agent"

    def _node_budget(self, state: WorkflowState) -> WorkflowState:
        req = state.user_request
        dest = state.selected_destination
        assert dest is not None

        attempt_no = state.budget_optimization_attempts + 1
        self._record_progress(state, "budget_agent_running", 50)
        self._log(
            state,
            AgentExecutionLogEntry(
                agent_name="Budget Agent",
                stage="budget_analysis",
                status="started",
                attempt=attempt_no,
                model_used=req.llm_model,
                input_summary=(
                    f"Destination: {dest.destination_name} | Budget ₹{int(req.budget_inr):,} | "
                    f"Optimize={state.optimize_budget_flag}"
                ),
            ),
        )

        res = self.budget_agent.run(
            req=req,
            destination=dest,
            optimize_for_budget=state.optimize_budget_flag,
            optimization_feedback=state.budget_feedback,
        )
        state.budget_output = res.output

        if res.output.used_fallback and res.error:
            msg = f"Budget Agent used deterministic estimator ({res.error})."
            if msg not in state.warnings:
                state.warnings.append(msg)

        if self.db:
            self.db.save_budget(state.plan_id, res.output, optimization_round=attempt_no)

        b = res.output.breakdown
        self._record_progress(state, "budget_agent_completed", 68)
        self._log(
            state,
            AgentExecutionLogEntry(
                agent_name="Budget Agent",
                stage="budget_analysis",
                status="completed",
                attempt=attempt_no,
                duration_ms=res.duration_ms,
                model_used=res.output.model_used,
                used_fallback=res.output.used_fallback,
                output_summary=(
                    f"Estimated Total: ₹{int(b.total_estimated_inr):,} "
                    f"(₹{int(b.per_person_inr):,}/person) | Within Budget: {b.within_budget}"
                ),
                error_message=res.error,
            ),
        )
        return state

    def _route_after_budget(self, state: WorkflowState) -> str:
        """Check for budget exceedance; optimize or request alternative destination."""
        req = state.user_request
        budget_out = state.budget_output
        dest = state.selected_destination
        if not budget_out or not dest:
            return "finalize"

        b = budget_out.breakdown
        if not b.within_budget:
            if state.budget_optimization_attempts < Config.MAX_BUDGET_OPTIMIZATION_LOOPS:
                state.budget_optimization_attempts += 1
                state.optimize_budget_flag = True
                state.budget_feedback = (
                    f"Estimated ₹{int(b.total_estimated_inr):,} exceeds user budget ₹{int(req.budget_inr):,}. "
                    "Reduce transport, stay, and activity tiers while preserving safety reserve."
                )
                self._log(
                    state,
                    AgentExecutionLogEntry(
                        agent_name="Travel Coordinator",
                        stage="budget_validation",
                        status="retrying",
                        attempt=state.budget_optimization_attempts,
                        output_summary=state.budget_feedback,
                    ),
                )
                return "budget_agent"

            # Still over budget after optimization loops — check if we can switch destination
            if (
                b.total_estimated_inr > req.budget_inr * 1.25
                and not req.selected_destination_override
                and state.destination_retry_attempts < Config.MAX_DESTINATION_RETRIES
            ):
                state.destination_retry_attempts += 1
                state.optimize_budget_flag = False
                state.budget_optimization_attempts = 0
                state.rejected_destinations.append(dest.destination_name)
                state.destination_feedback = (
                    f"Optimized cost for {dest.destination_name} (₹{int(b.total_estimated_inr):,}) "
                    f"still exceeds ₹{int(req.budget_inr):,}. Suggest a closer budget-friendly destination."
                )
                state.warnings.append(state.destination_feedback)
                return "destination_agent"

            state.warnings.append(
                f"Budget Note: Even after optimization, estimated cost (₹{int(b.total_estimated_inr):,}) "
                f"exceeds target budget (₹{int(req.budget_inr):,}) by ₹{int(b.total_estimated_inr - req.budget_inr):,}. "
                "Consider economical alternatives listed in the Budget Dashboard."
            )

        self._log(
            state,
            AgentExecutionLogEntry(
                agent_name="Travel Coordinator",
                stage="budget_validation",
                status="completed",
                output_summary=(
                    f"Budget passed to Itinerary Agent (Daily Caps: Activity ₹{int(b.daily_activity_budget_cap_inr):,}, "
                    f"Food ₹{int(b.daily_food_budget_cap_inr):,})."
                ),
            ),
        )
        return "itinerary_agent"

    def _node_itinerary(self, state: WorkflowState) -> WorkflowState:
        req = state.user_request
        dest = state.selected_destination
        budget_out = state.budget_output
        assert dest is not None and budget_out is not None

        attempt_no = state.itinerary_reoptimization_attempts + 1
        self._record_progress(state, "itinerary_agent_running", 80)
        self._log(
            state,
            AgentExecutionLogEntry(
                agent_name="Itinerary Agent",
                stage="itinerary_generation",
                status="started",
                attempt=attempt_no,
                model_used=req.llm_model,
                input_summary=(
                    f"Destination: {dest.destination_name} | {req.duration_days} days from {req.start_date} | "
                    f"Daily Cap: ₹{int(budget_out.breakdown.daily_activity_budget_cap_inr + budget_out.breakdown.daily_food_budget_cap_inr):,}"
                ),
            ),
        )

        res = self.itinerary_agent.run(
            req=req,
            destination=dest,
            budget_output=budget_out,
            adjustment_feedback=state.itinerary_feedback,
        )
        state.itinerary_output = res.output

        if res.output.used_fallback and res.error:
            msg = f"Itinerary Agent used structured local planner ({res.error})."
            if msg not in state.warnings:
                state.warnings.append(msg)

        if self.db:
            self.db.save_itinerary(state.plan_id, res.output)

        self._record_progress(state, "itinerary_agent_completed", 92)
        self._log(
            state,
            AgentExecutionLogEntry(
                agent_name="Itinerary Agent",
                stage="itinerary_generation",
                status="completed",
                attempt=attempt_no,
                duration_ms=res.duration_ms,
                model_used=res.output.model_used,
                used_fallback=res.output.used_fallback,
                output_summary=(
                    f"Generated {len(res.output.days)}-day schedule | "
                    f"Variable trip cost: ₹{int(res.output.total_itinerary_variable_cost_inr):,}"
                ),
                error_message=res.error,
            ),
        )
        return state

    def _route_after_itinerary(self, state: WorkflowState) -> str:
        """Detect budget overruns between Itinerary Agent output and Budget Agent caps."""
        req = state.user_request
        budget_out = state.budget_output
        itin_out = state.itinerary_output
        if not budget_out or not itin_out:
            return "finalize"

        is_overrun, projected_total, overrun_amt = BudgetCalculator.check_itinerary_overrun(
            budget_out, itin_out, req.budget_inr
        )

        # Only trigger re-optimization if budget itself was supposed to fit or overrun is meaningful (> ₹250)
        if (
            is_overrun
            and overrun_amt > 250.0
            and state.itinerary_reoptimization_attempts < Config.MAX_ITINERARY_REOPTIMIZATION_LOOPS
        ):
            state.itinerary_reoptimization_attempts += 1
            state.optimize_budget_flag = True
            state.budget_optimization_attempts += 1
            state.budget_feedback = (
                f"Itinerary projected total ₹{int(projected_total):,} exceeds budget ₹{int(req.budget_inr):,} "
                f"by ₹{int(overrun_amt):,}. Optimize fixed & daily caps."
            )
            state.itinerary_feedback = (
                f"Trim daily paid activities and dining by ₹{int(overrun_amt / max(1, req.duration_days)):,}/day "
                "to keep total trip expenditure within budget."
            )
            state.warnings.append(
                f"Coordinator detected itinerary budget overrun (₹{int(overrun_amt):,}); triggering Budget + Itinerary re-optimization."
            )
            self._log(
                state,
                AgentExecutionLogEntry(
                    agent_name="Travel Coordinator",
                    stage="overrun_detection",
                    status="retrying",
                    attempt=state.itinerary_reoptimization_attempts,
                    output_summary=state.budget_feedback,
                ),
            )
            return "budget_agent"

        self._log(
            state,
            AgentExecutionLogEntry(
                agent_name="Travel Coordinator",
                stage="final_validation",
                status="completed",
                output_summary=(
                    f"Cross-agent consistency verified (Projected total: ₹{int(projected_total):,} vs Budget ₹{int(req.budget_inr):,})."
                ),
            ),
        )
        return "finalize"

    def _node_finalize(self, state: WorkflowState) -> WorkflowState:
        req = state.user_request
        dest_out = state.destination_output
        selected = state.selected_destination
        budget_out = state.budget_output
        itin_out = state.itinerary_output

        assert dest_out and selected and budget_out and itin_out

        # Assemble clear accommodation and transportation recommendations
        accom_suggestions = [
            f"Primary Fit: {req.accommodation_preference} in {selected.destination_name} "
            f"(~₹{int(budget_out.breakdown.accommodation_inr / max(1, budget_out.breakdown.accommodation_nights)):,}/night est. for {budget_out.breakdown.accommodation_nights} nights).",
            "Choose properties near central transit or primary sightseeing clusters to cut daily cab fares.",
            "Look for stays offering complimentary breakfast and flexible cancellation.",
        ]
        transport_recs = [
            f"Intercity Mode: {req.preferred_transportation} between {req.starting_location} and {selected.destination_name} "
            f"(~{int(selected.estimated_travel_distance_km)} km one-way; ~₹{int(budget_out.breakdown.transportation_inr):,} round-trip group est.).",
            f"Local Mobility: Allocate ~₹{int(budget_out.breakdown.local_transportation_inr):,} total for local autos, buses, or rented two-wheelers.",
        ]

        report = FinalTravelReport(
            plan_id=state.plan_id,
            title=f"{req.starting_location} to {selected.destination_name} ({req.duration_days}D/{max(1, req.duration_days - 1)}N)",
            created_at=datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"),
            user_request=req,
            destination_output=dest_out,
            selected_destination=selected,
            budget_output=budget_out,
            itinerary_output=itin_out,
            accommodation_suggestions=accom_suggestions,
            transportation_recommendations=transport_recs,
            warnings=state.warnings,
            execution_logs=state.logs,
        )
        state.final_report = report
        state.current_stage = "completed"
        state.status = "completed"
        state.progress_pct = 100

        if self.db:
            self.db.save_final_report(report)

        return state

    def run(self, req: UserTravelRequest, plan_id: Optional[str] = None) -> FinalTravelReport:
        """Run the full multi-agent workflow synchronously and return FinalTravelReport."""
        pid = plan_id
        if self.db and not pid:
            pid = self.db.create_plan(req)
        elif not pid:
            pid = f"plan-{int(time.time())}"

        initial_state = WorkflowState(plan_id=pid, user_request=req)
        try:
            final_state = self._graph.invoke(initial_state)
            if not final_state.final_report:
                raise RuntimeError("Workflow finished without producing a FinalTravelReport.")
            return final_state.final_report
        except Exception as exc:
            if self.db:
                self.db.update_plan_progress(
                    plan_id=pid,
                    status="failed",
                    current_stage="failed",
                    progress_pct=100,
                    error_message=str(exc),
                )
                self.db.add_agent_log(
                    pid,
                    AgentExecutionLogEntry(
                        agent_name="Travel Coordinator",
                        stage="workflow_error",
                        status="failed",
                        error_message=str(exc),
                    ),
                )
            raise
