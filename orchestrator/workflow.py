"""Lightweight LangGraph-compatible StateGraph engine for multi-agent orchestration."""

from typing import Callable, Dict, Optional

from orchestrator.state_manager import WorkflowState

END = "__END__"
NodeFn = Callable[[WorkflowState], WorkflowState]
RouterFn = Callable[[WorkflowState], str]


class CompiledStateGraph:
    """Executable state machine compiled from nodes and conditional edges."""

    def __init__(
        self,
        nodes: Dict[str, NodeFn],
        edges: Dict[str, str],
        conditional_edges: Dict[str, RouterFn],
        entry_point: str,
    ) -> None:
        self.nodes = nodes
        self.edges = edges
        self.conditional_edges = conditional_edges
        self.entry_point = entry_point

    def invoke(self, initial_state: WorkflowState) -> WorkflowState:
        """Execute graph nodes sequentially until END or step guardrail is reached."""
        state = initial_state
        current_node: Optional[str] = self.entry_point

        while current_node and current_node != END:
            if state.total_steps_executed >= state.max_total_steps:
                state.warnings.append(
                    f"Coordinator terminated workflow loop safely at step limit ({state.max_total_steps})."
                )
                if "finalize" in self.nodes and current_node != "finalize":
                    current_node = "finalize"
                else:
                    break

            node_fn = self.nodes.get(current_node)
            if node_fn is None:
                raise KeyError(f"Unknown workflow node: {current_node}")

            state.total_steps_executed += 1
            state = node_fn(state)

            if current_node in self.conditional_edges:
                current_node = self.conditional_edges[current_node](state)
            elif current_node in self.edges:
                current_node = self.edges[current_node]
            else:
                current_node = END

        return state


class TravelStateGraph:
    """Builder for defining agent nodes, direct edges, and conditional validation edges."""

    def __init__(self) -> None:
        self._nodes: Dict[str, NodeFn] = {}
        self._edges: Dict[str, str] = {}
        self._conditional_edges: Dict[str, RouterFn] = {}
        self._entry_point: str = ""

    def add_node(self, name: str, fn: NodeFn) -> None:
        self._nodes[name] = fn

    def set_entry_point(self, name: str) -> None:
        self._entry_point = name

    def add_edge(self, src: str, dst: str) -> None:
        self._edges[src] = dst

    def add_conditional_edges(self, src: str, router: RouterFn) -> None:
        self._conditional_edges[src] = router

    def compile(self) -> CompiledStateGraph:
        if not self._entry_point or self._entry_point not in self._nodes:
            raise ValueError("Workflow entry_point must reference a registered node.")
        return CompiledStateGraph(
            nodes=dict(self._nodes),
            edges=dict(self._edges),
            conditional_edges=dict(self._conditional_edges),
            entry_point=self._entry_point,
        )
