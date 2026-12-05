"""Input validation ("Guardrails" in the proposal). Kept dependency-free (plain
pydantic) so the prototype has no fragile third-party guardrails package to install
under time pressure.
"""
from pydantic import BaseModel, field_validator

ALLOWED_BLOOD_TYPES = {"O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"}
ALLOWED_DECISIONS = {"approve", "modify", "reject"}


class StockDropEvent(BaseModel):
    hospital_id: int
    blood_type: str

    @field_validator("blood_type")
    @classmethod
    def check_blood_type(cls, v):
        if v not in ALLOWED_BLOOD_TYPES:
            raise ValueError(f"blood_type must be one of {sorted(ALLOWED_BLOOD_TYPES)}")
        return v

    @field_validator("hospital_id")
    @classmethod
    def check_hospital_id(cls, v):
        if v <= 0:
            raise ValueError("hospital_id must be a positive integer")
        return v


class ApprovalDecision(BaseModel):
    approver: str
    decision: str
    modified_units: int | None = None

    @field_validator("decision")
    @classmethod
    def check_decision(cls, v):
        if v not in ALLOWED_DECISIONS:
            raise ValueError(f"decision must be one of {sorted(ALLOWED_DECISIONS)}")
        return v

    @field_validator("approver")
    @classmethod
    def check_approver(cls, v):
        if not v or not v.strip():
            raise ValueError("approver name is required for the audit log")
        return v
