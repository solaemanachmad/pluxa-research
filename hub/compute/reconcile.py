"""Read-only reconciliation decisions for uncertain remote executions."""
from dataclasses import dataclass

from hub.compute.contracts import State


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str


async def inspect(row, registry):
    if row["state"] != "reconcile":
        raise ValueError("Job is not awaiting reconciliation")
    if not row.get("provider") or not row.get("execution"):
        return Decision("manual", "Submission identity is uncertain")
    try:
        provider = registry.get(row["provider"])
        run = await provider.status(row["execution"])
    except Exception:
        return Decision("manual", "Provider execution cannot be verified")
    if run.id != row["execution"]:
        return Decision("manual", "Execution identity mismatch")
    if run.state == State.COMPLETED:
        return Decision("collect", "Provider reports completion")
    if run.state in {State.FAILED, State.CANCELLED}:
        return Decision(run.state.value, "Provider reports terminal state")
    return Decision("wait", "Execution is not terminal")
