"""ECO-001 shared decision primitives. No transport, credentials or approval.
D-only callers must never turn a threshold result into professional acceptance.
"""
from dataclasses import dataclass
from .authoring_budget import require, digest

PRIMARY = "EVALUATOR_PRIMARY"
SECONDARY = "EVALUATOR_SECONDARY"
DUAL = "DUAL"
SINGLE = "SINGLE_PILOT_UNCALIBRATED"

@dataclass(frozen=True)
class Q2Plan:
    mode: str
    roles: tuple[str, ...]
    scope: str = "D_TECHNICAL_ONLY"
    @property
    def fingerprint(self):
        return digest({"mode":self.mode,"roles":self.roles,"scope":self.scope})


def plan_d(mode=DUAL):
    # Explicit internal engineering selection only; never a live Owner policy.
    require(mode in (DUAL,SINGLE), "Q2_MODE_NOT_AVAILABLE_D")
    return Q2Plan(mode,(PRIMARY,SECONDARY) if mode==DUAL else (PRIMARY,))


def threshold_preview(rows, slots, material_slots):
    """Exact integer arithmetic on a complete, already validated ledger.
    Does not authenticate evaluator evidence or authorize any effect.
    MEDIUM cannot be assumed immaterial in this limited D implementation.
    """
    slots=tuple(slots); material_slots=tuple(material_slots)
    require(bool(slots) and len(set(slots))==len(slots) and bool(material_slots)
            and set(material_slots)<=set(slots), "ECO_RUBRIC_REQUIRED")
    require(type(rows) is list and all(type(row) is dict for row in rows),"ECO_ROWS_INVALID")
    require(len(rows)==len(slots) and {row.get("slot") for row in rows}==set(slots),"ECO_ROWS_INVALID")
    require(all(type(row.get("score")) is int and 0<=row["score"]<=5
                and row.get("severity") in {"NONE","LOW","MEDIUM","HIGH","CRITICAL"} for row in rows),"ECO_ROWS_INVALID")
    reasons=[]
    if sum(row["score"] for row in rows)<4*len(rows): reasons.append("MEAN_BELOW_4")
    if any(row["score"]<3 for row in rows): reasons.append("INDIVIDUAL_BELOW_3")
    if any(row["slot"] in material_slots and row["score"]<4 for row in rows): reasons.append("MATERIAL_BELOW_4")
    if any(row["severity"] in {"HIGH","CRITICAL"} for row in rows): reasons.append("HIGH_CRITICAL_UNRESOLVED")
    if any(row["severity"]=="MEDIUM" for row in rows): reasons.append("MEDIUM_REVIEW_REQUIRED")
    return {"thresholds_satisfied":not reasons,"reasons":reasons,"scope":"D_THRESHOLD_PREVIEW_ONLY","professional_verified":False,"owner_approved":False}
