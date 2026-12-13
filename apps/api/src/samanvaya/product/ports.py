"""Version-1 seam: product owns facts and permissions; intelligence uses these ports.

Interfaces only. No mock identity, database access or model execution is implemented here.
"""
from dataclasses import dataclass
from typing import Literal, Protocol, TypedDict


@dataclass(frozen=True)
class RequestContext:
    uid: str
    workspace_id: str
    roles: frozenset[str]
    supplier_ids: frozenset[str]
    # A previous supplier assignment excludes self-dealing without granting access.
    excluded_supplier_ids: frozenset[str] = frozenset()


class Requirement(TypedDict):
    request_id: str
    requirement_version: int
    profile_id: str
    profile_version: int
    product_query: str
    quantity: str
    unit: str
    budget_minor: int | None
    currency: str
    deadline: str
    destination: str
    required_evidence: list[str]


class Offer(TypedDict):
    offer_id: str
    supplier_id: str
    source_revision: str
    quantity: str
    unit: str
    price_minor: int
    currency: str
    observed_at: str | None
    published_at: str
    evidence_ids: list[str]


@dataclass(frozen=True)
class DocumentContent:
    file_id: str
    media_type: str
    content: bytes
    source_revision: str


class EventDraft(TypedDict):
    run_id: str
    task_id: str
    parent_task_id: str | None
    type: str
    agent: Literal["manager", "supplier", "evidence", "alternatives", "documents"]
    requirement_version: int
    source_versions: dict[str, str]
    payload: dict[str, object]


class SourcingProposal(TypedDict):
    request_id: str
    requirement_version: int
    source_versions: dict[str, str]
    candidate_offer_ids: list[str]
    public_summary: str
    unresolved_fields: list[str]


class ExtractionDraft(TypedDict):
    file_id: str
    profile_version: int
    source_revision: str
    suggested_fields: dict[str, object]
    page_references: dict[str, list[int]]
    uncertain_fields: list[str]


class ToolGateway(Protocol):
    async def search_offers(self, context: RequestContext, requirement: Requirement) -> list[Offer]: ...
    async def read_evidence(self, context: RequestContext, file_id: str) -> dict[str, object]: ...
    async def read_document(self, context: RequestContext, file_id: str) -> DocumentContent: ...
    async def emit_event(self, context: RequestContext, event: EventDraft) -> None: ...


class AgentService(Protocol):
    async def run_sourcing(
        self, context: RequestContext, requirement: Requirement,
        gateway: ToolGateway, *, run_id: str,
    ) -> SourcingProposal: ...
    async def extract_document(self, context: RequestContext, file_id: str, profile_version: int, gateway: ToolGateway) -> ExtractionDraft: ...
