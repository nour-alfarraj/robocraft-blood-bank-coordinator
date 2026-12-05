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


MAX_APPROVER_LEN = 100
MAX_UNITS = 500  # far above any realistic single-request transfer; blocks nonsense/abuse values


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
        if len(v) > MAX_APPROVER_LEN:
            raise ValueError(f"approver name must be at most {MAX_APPROVER_LEN} characters")
        # The approver field is free text stored verbatim in the audit log for human
        # readability. It is never interpolated into a prompt, a shell command, or a
        # SQL string (sqlite3 parameter binding is used everywhere in app/tools.py),
        # so it cannot act as an instruction-injection or SQL-injection vector. We still
        # reject raw control characters to keep the audit log clean and unambiguous.
        if any(ord(ch) < 32 for ch in v if ch not in ("\t",)):
            raise ValueError("approver name must not contain control characters")
        return v

    @field_validator("modified_units")
    @classmethod
    def check_modified_units(cls, v):
        if v is not None and not (0 < v <= MAX_UNITS):
            raise ValueError(f"modified_units must be between 1 and {MAX_UNITS}")
        return v
