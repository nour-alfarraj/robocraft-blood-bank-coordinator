"""
FastAPI service exposing the agent as described in the proposal:
  POST /events/stock-drop   -- trigger the agent (the "goal", fired by an event not a chat question)
  GET  /plans/{request_id}  -- inspect the proposed plan while it's pending approval
  POST /plans/{request_id}/decision -- the human-approval gate (approve / modify / reject)

Run:
    uvicorn app.main:app --reload
"""
from fastapi import FastAPI, HTTPException
from pydantic import ValidationError

from app import agent
from app.guardrails import ApprovalDecision, StockDropEvent
from app.tools import ToolError

app = FastAPI(title="Smart Blood Bank Coordinator")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/events/stock-drop")
def stock_drop(event: StockDropEvent):
    try:
        refreshed = agent.reevaluate_if_new_event(event.hospital_id, event.blood_type)
        if refreshed is not None:
            return refreshed
        return agent.run_coordinator(event.hospital_id, event.blood_type)
    except ToolError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.get("/plans/{request_id}")
def get_plan(request_id: int):
    try:
        return agent.get_plan(request_id)
    except ToolError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/plans/{request_id}/decision")
def decide(request_id: int, decision: ApprovalDecision):
    try:
        return agent.approve_plan(
            request_id, decision.approver, decision.decision, decision.modified_units
        )
    except ToolError as e:
        raise HTTPException(status_code=409, detail=str(e))
