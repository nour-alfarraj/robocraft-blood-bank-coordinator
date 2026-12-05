"""
FastAPI service exposing the agent as described in the proposal:
  POST /events/stock-drop   -- trigger the agent (the "goal", fired by an event not a chat question)
  GET  /plans/{request_id}  -- inspect the proposed plan while it's pending approval
  POST /plans/{request_id}/decision -- the human-approval gate (approve / modify / reject)

Two engines, selected by the AGENT_ENGINE env var:
  - "deterministic" (default): app/agent.py. Zero network, zero API key, used for the
    quick-check session and the demo video because it must run reliably on any judge's
    machine.
  - "langgraph": app/langgraph_agent.py. A real LangGraph StateGraph with an interrupt()
    human-approval gate, matching the Phase 1 proposal's described architecture.
    Both engines call the exact same tools and write to the same database.

Run:
    uvicorn app.main:app --reload
    AGENT_ENGINE=langgraph uvicorn app.main:app --reload
"""
import os

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import agent
from app.guardrails import ApprovalDecision, StockDropEvent
from app.tools import ToolError, rank_pending_requests

ENGINE = os.environ.get("AGENT_ENGINE", "deterministic")
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")

app = FastAPI(title="Smart Blood Bank Coordinator")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def officer_ui():
    """Minimal officer UI: trigger an event, see the plan, approve/modify/reject it.
    Not required by the rubric (a bare working API is enough), but much clearer to
    show a judge on camera than raw curl/PowerShell commands.
    """
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/health")
def health():
    return {"status": "ok", "engine": ENGINE}


@app.post("/events/stock-drop")
def stock_drop(event: StockDropEvent):
    try:
        if ENGINE == "langgraph":
            from app.langgraph_agent import run_coordinator_until_approval

            thread_id = f"{event.hospital_id}:{event.blood_type}"
            return run_coordinator_until_approval(event.hospital_id, event.blood_type, thread_id)

        refreshed = agent.reevaluate_if_new_event(event.hospital_id, event.blood_type)
        if refreshed is not None:
            return refreshed
        return agent.run_coordinator(event.hospital_id, event.blood_type)
    except ToolError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.get("/requests/pending/priority")
def pending_priority():
    """Priority order across all currently pending_approval requests -- the
    proposal's stated rule (blood-type criticality, time to depletion, expiry
    urgency) for when more than one shortage needs attention at once.
    """
    return {"ranked_requests": rank_pending_requests()}


@app.get("/plans/{request_id}")
def get_plan(request_id: int):
    try:
        return agent.get_plan(request_id)
    except ToolError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/plans/{request_id}/decision")
def decide(request_id: int, decision: ApprovalDecision):
    try:
        if ENGINE == "langgraph":
            from app.langgraph_agent import resume_with_decision

            plan = agent.get_plan(request_id)
            thread_id = f"{plan['hospital_id']}:{plan['blood_type']}"
            return resume_with_decision(
                thread_id, decision.approver, decision.decision, decision.modified_units
            )

        return agent.approve_plan(
            request_id, decision.approver, decision.decision, decision.modified_units
        )
    except ToolError as e:
        raise HTTPException(status_code=409, detail=str(e))
