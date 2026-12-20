"""Typed workflow state shared across the multi-agent Travel Coordinator graph."""

from typing import List, Optional
from pydantic import BaseModel, Field

from models.schemas import (
    AgentExecutionLogEntry,
    BudgetAgentOutput,
    DestinationAgentOutput,
    DestinationRecommendation,
    FinalTravelReport,
    ItineraryAgentOutput,
    UserTravelRequest,
)


class WorkflowState(BaseModel):
    """Mutable state passed between nodes of the multi-agent travel workflow."""

    plan_id: str
    user_request: UserTravelRequest

    # Progress & lifecycle
    current_stage: str = "initializing"
    status: str = "running"
    progress_pct: int = 5

    # Agent 1: Destination state
    destination_output: Optional[DestinationAgentOutput] = None
    selected_destination: Optional[DestinationRecommendation] = None
    rejected_destinations: List[str] = Field(default_factory=list)
    destination_feedback: str = ""
    destination_retry_attempts: int = 0

    # Agent 2: Budget state
    budget_output: Optional[BudgetAgentOutput] = None
    optimize_budget_flag: bool = False
    budget_feedback: str = ""
    budget_optimization_attempts: int = 0

    # Agent 3: Itinerary state
    itinerary_output: Optional[ItineraryAgentOutput] = None
    itinerary_feedback: str = ""
    itinerary_reoptimization_attempts: int = 0

    # Loop safety & observability
    total_steps_executed: int = 0
    max_total_steps: int = 16
    warnings: List[str] = Field(default_factory=list)
    logs: List[AgentExecutionLogEntry] = Field(default_factory=list)
    final_report: Optional[FinalTravelReport] = None
    error: str = ""
