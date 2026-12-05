"""Write-admission checks for authority epoch and fencing-token claims."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .store import AuthorityStore, AuthorityLease


@dataclass(frozen=True)
class WriterClaim:
    region: str
    epoch: int
    fencing_token: int
    principal: str

    def __post_init__(self) -> None:
        if self.region not in {"A", "B"}:
            raise ValueError("region must be A or B")
        if self.epoch <= 0 or self.fencing_token <= 0:
            raise ValueError("epoch and fencing_token must be positive")
        if not self.principal.strip():
            raise ValueError("principal must be non-empty")

    def to_dict(self) -> dict[str, Any]:
        return {"region": self.region, "epoch": self.epoch,
                "fencing_token": self.fencing_token, "principal": self.principal}


class WriteAdmissionGate:
    """Local adapter contract; callers must pass a currently issued claim."""
    def __init__(self, store: AuthorityStore):
        self.store = store

    def authorize(self, claim: WriterClaim, *, now: str) -> AuthorityLease:
        lease = self.store.authorize_write(claim.region, claim.epoch, claim.fencing_token, now=now)
        if not claim.principal:
            raise ValueError("writer principal is required")
        return lease
