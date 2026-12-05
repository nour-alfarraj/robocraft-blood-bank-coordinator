"""
LangGraph version of the orchestrator (matches the Phase 1 proposal's described
architecture: LangGraph + LangChain, interrupt() for the human-approval gate).

This is a SEPARATE engine from app/agent.py's deterministic planner, selected via:

    AGENT_ENGINE=langgraph

It reuses the exact same tools (app/tools.py) and the exact same execution/audit
logic (app.agent.approve_plan, _create_request, _log) so both engines write to the
same database shape and both are inspectable through the same FastAPI endpoints.
Only the STEP-SELECTION / control-flow plumbing differs: here it's an explicit
LangGraph StateGraph with nodes, conditional edges, and a real interrupt() that
pauses execution until a human decision resumes it -- not a plain Python if/else.

Why keep both engines instead of replacing the default: the deterministic engine
needs zero network access and zero API key, which is what the quick-check session
and the demo video rely on for reliability ("الثبات عند تكرار التشغيل"). This
LangGraph engine is the one to point to when asked "where is LangGraph in your
code", and can be made the default once the team is confident demoing it live.
"""
from __future__ import annotations

from typing import TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from langgraph.types import Command, interrupt

from app import agent
from app.db import get_conn
from app.tools import find_eligible_donors, find_surplus_hospitals, get_expected_usage, get_stock


class CoordinatorState(TypedDict, total=False):
    hospital_id: int
    blood_type: str
    stock: dict
    usage: dict
    units_needed: int
    surplus: list
    donors: list
    source: str
    plan: dict
    trace: list
    request_id: int
    decision: dict
    outcome: dict


def node_get_stock(state: CoordinatorState) -> CoordinatorState:
    stock = get_stock(state["hospital_id"], state["blood_type"])
    trace = state.get("trace", []) + [{"step": "get_stock", "result": stock}]
    return {"stock": stock, "trace": trace}


def route_after_stock(state: CoordinatorState) -> str:
    stock = state["stock"]
    if not stock["below_threshold"] and not stock["expiring_soon_unit_ids"]:
        return "no_action"
    return "get_usage"


def node_get_usage(state: CoordinatorState) -> CoordinatorState:
    usage = get_expected_usage(state["hospital_id"], state["blood_type"], horizon_hours=72)
    units_needed = max(usage["expected_units_needed"] - state["stock"]["available_units"], 1)
    trace = state["trace"] + [{"step": "get_expected_usage", "result": usage}]
    return {"usage": usage, "units_needed": units_needed, "trace": trace}


def node_find_surplus(state: CoordinatorState) -> CoordinatorState:
    surplus = find_surplus_hospitals(state["blood_type"], exclude_hospital_id=state["hospital_id"])
    trace = state["trace"] + [{"step": "find_surplus_hospitals", "result": surplus}]
    return {"surplus": surplus, "trace": trace}


def route_after_surplus(state: CoordinatorState) -> str:
    total = sum(h["surplus_units"] for h in state["surplus"])
    if state["surplus"] and total >= state["units_needed"]:
        return "draft_plan"
    return "find_donors"


def node_find_donors(state: CoordinatorState) -> CoordinatorState:
    with get_conn() as conn:
        region = conn.execute(
            "SELECT city FROM hospitals WHERE id=?", (state["hospital_id"],)
        ).fetchone()[0]
    donors = find_eligible_donors(state["blood_type"], region)
    trace = state["trace"] + [{"step": "find_eligible_donors", "result": donors}]
    return {"donors": donors, "trace": trace}


def node_draft_plan(state: CoordinatorState) -> CoordinatorState:
    surplus = state.get("surplus", [])
    donors = state.get("donors", [])
    total_surplus = sum(h["surplus_units"] for h in surplus)
    source = "surplus_transfer" if (surplus and total_surplus >= state["units_needed"]) else "donor_appeal"
    chosen_hospital = surplus[0] if source == "surplus_transfer" else None
    regular_donor_count = sum(1 for d in donors if d["is_regular_donor"])

    plan = {
        "proposed_action": source,
        "hospital_id": state["hospital_id"],
        "blood_type": state["blood_type"],
        "units_needed": state["units_needed"],
        "surplus_candidate": chosen_hospital,
        "eligible_donor_count": len(donors),
        "regular_donor_count": regular_donor_count,
        "justification": agent._build_justification(
            state["stock"], state["usage"], surplus, donors, regular_donor_count, source
        ),
        "alternatives": agent._build_alternatives(surplus, donors, source),
        "risks": agent._build_risks(state["stock"], source),
    }
    trace = state["trace"] + [{"step": "draft_plan", "result": plan}]

    request_id = agent._create_request(
        state["hospital_id"], state["blood_type"], state["units_needed"], status="pending_approval", plan=plan
    )
    agent._log(request_id, "plan_created", plan)

    return {"plan": plan, "trace": trace, "request_id": request_id, "source": source}


def node_human_approval(state: CoordinatorState) -> CoordinatorState:
    """Pauses the graph (checkpointed) until a human resumes it with a decision.

    Resume with: graph.invoke(Command(resume={"approver": ..., "decision": ..., "modified_units": ...}), config)
    """
    decision = interrupt(
        {
            "request_id": state["request_id"],
            "plan": state["plan"],
            "ask": "approve / modify / reject",
        }
    )
    return {"decision": decision}


def node_execute(state: CoordinatorState) -> CoordinatorState:
    decision = state["decision"]
    outcome = agent.approve_plan(
        state["request_id"],
        approver=decision["approver"],
        decision=decision["decision"],
        modified_units=decision.get("modified_units"),
    )
    return {"outcome": outcome}


def node_no_action(state: CoordinatorState) -> CoordinatorState:
    request_id = agent._create_request(state["hospital_id"], state["blood_type"], 0, status="no_action_needed")
    agent._log(request_id, "no_shortage_detected", state["stock"])
    return {"request_id": request_id, "outcome": {"status": "no_action_needed"}}


def build_graph():
    graph = StateGraph(CoordinatorState)
    graph.add_node("get_stock", node_get_stock)
    graph.add_node("get_usage", node_get_usage)
    graph.add_node("find_surplus", node_find_surplus)
    graph.add_node("find_donors", node_find_donors)
    graph.add_node("draft_plan", node_draft_plan)
    graph.add_node("human_approval", node_human_approval)
    graph.add_node("execute", node_execute)
    graph.add_node("no_action", node_no_action)

    graph.set_entry_point("get_stock")
    graph.add_conditional_edges("get_stock", route_after_stock, {"get_usage": "get_usage", "no_action": "no_action"})
    graph.add_edge("get_usage", "find_surplus")
    graph.add_conditional_edges(
        "find_surplus", route_after_surplus, {"draft_plan": "draft_plan", "find_donors": "find_donors"}
    )
    graph.add_edge("find_donors", "draft_plan")
    graph.add_edge("draft_plan", "human_approval")
    graph.add_edge("human_approval", "execute")
    graph.add_edge("execute", END)
    graph.add_edge("no_action", END)

    return graph.compile(checkpointer=MemorySaver())


_GRAPH = None


def get_graph():
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_graph()
    return _GRAPH


def run_coordinator_until_approval(hospital_id: int, blood_type: str, thread_id: str) -> dict:
    """Runs the graph up to (and including) the interrupt. Returns the pending plan,
    or the no-action result if there was no shortage.
    """
    config = {"configurable": {"thread_id": thread_id}}
    result = get_graph().invoke({"hospital_id": hospital_id, "blood_type": blood_type, "trace": []}, config)

    if "__interrupt__" in result:
        payload = result["__interrupt__"][0].value
        return {"status": "pending_approval", "request_id": payload["request_id"], "plan": payload["plan"]}
    return result["outcome"]


def resume_with_decision(thread_id: str, approver: str, decision: str, modified_units: int = None) -> dict:
    """Resumes a graph paused at human_approval with an explicit decision."""
    config = {"configurable": {"thread_id": thread_id}}
    result = get_graph().invoke(
        Command(resume={"approver": approver, "decision": decision, "modified_units": modified_units}), config
    )
    return result["outcome"]
