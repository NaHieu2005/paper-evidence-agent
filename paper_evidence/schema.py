from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Id = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")]
Question = Annotated[Text, Field(max_length=1000)]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Source(Schema):
    document_id: Id
    title: Text
    section: Text
    chunk_id: Id
    url: str | None = None
    doi: str | None = None
    page: int | None = Field(default=None, ge=1)


class Chunk(Source):
    text: Text

    def source(self) -> Source:
        return Source.model_validate(self.model_dump(exclude={"text"}))


class Corpus(Schema):
    kind: Literal["synthetic", "local"]
    chunks: list[Chunk] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_chunks(self):
        if len({chunk.chunk_id for chunk in self.chunks}) != len(self.chunks):
            raise ValueError("duplicate chunk ID")
        return self


class SearchHit(Source):
    score: float


MeasurementField = Literal[
    "method", "experiment", "baseline", "metric", "unit", "value",
    "direction", "scope", "conditions",
]
CORE_FIELDS: tuple[MeasurementField, ...] = ("method", "metric", "unit", "value", "scope")


class Measurement(Schema):
    method: Text | None = None
    experiment: Text | None = None
    baseline: Text | None = None
    metric: Text | None = None
    unit: Text | None = None
    value: Text | None = None
    direction: Text | None = None
    scope: Text | None = None
    conditions: Text | None = None


class Subquestion(Schema):
    task_id: Id
    question: Text
    required_fields: list[MeasurementField] = Field(min_length=1)


class Plan(Schema):
    tasks: list[Subquestion] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def unique_tasks(self):
        if len({task.task_id for task in self.tasks}) != len(self.tasks):
            raise ValueError("duplicate task ID")
        return self


class SearchSections(Schema):
    action: Literal["search_sections"]
    query: Question
    top_k: int = Field(ge=1, le=100)


class ReadSection(Schema):
    action: Literal["read_section"]
    chunk_id: Id


class RecordEvidence(Schema):
    action: Literal["record_evidence"]
    chunk_id: Id
    quote: Text
    measurement: Measurement


class FinishResearch(Schema):
    action: Literal["finish"]


ResearchAction = Annotated[
    SearchSections | ReadSection | RecordEvidence | FinishResearch,
    Field(discriminator="action"),
]


class ResearchDecision(Schema):
    decision: ResearchAction


class EvidenceRecord(Schema):
    evidence_id: Id
    source: Source
    quote: Text
    measurement: Measurement


class Claim(Schema):
    claim_id: Id
    task_id: Id
    measurement: Measurement
    citations: dict[MeasurementField, list[Id]]


class Draft(Schema):
    claims: list[Claim]

    @model_validator(mode="after")
    def unique_claims(self):
        if len({claim.claim_id for claim in self.claims}) != len(self.claims):
            raise ValueError("duplicate claim ID")
        return self


class BatchAnswer(Schema):
    plan: Plan
    records: list[RecordEvidence]
    draft: Draft


class ReviewVerdict(Schema):
    claim_id: Id
    status: Literal["supported", "needs_evidence", "rejected"]
    missing_fields: list[MeasurementField]
    reason: Text
    search_hint: Text | None = None


class SemanticReview(Schema):
    verdicts: list[ReviewVerdict]


class Feedback(Schema):
    task_id: Id
    claim_id: Id | None = None
    status: Literal["needs_evidence", "rejected"]
    code: Literal[
        "missing_fields", "no_finding", "invalid_citation", "incompatible_experiments",
        "unknown_task", "semantic_review",
    ]
    missing_fields: list[MeasurementField] = Field(default_factory=list)
    reason: Text
    evidence_ids: list[Id] = Field(default_factory=list)
    source_ids: list[Id] = Field(default_factory=list)
    search_hint: Text | None = None


class Limits(Schema):
    searches: int = Field(default=8, ge=1)
    reads: int = Field(default=12, ge=1, le=100)
    records: int = Field(default=24, ge=1)
    reviews: int = Field(default=2, ge=0)
    model_calls: int = Field(default=40, ge=3)


class Role(StrEnum):
    PLANNER = "planner"
    RESEARCHER = "researcher"
    WRITER = "writer"
    VERIFIER = "verifier"
    BASELINE = "baseline"
    WORKFLOW = "workflow"


class TokenUsage(Schema):
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class TraceEvent(Schema):
    sequence: int
    role: Role
    action: str
    round: int
    status: Literal["ok", "denied", "error"]
    reason_code: str | None = None
    query: str | None = None
    source_ids: list[Id] = Field(default_factory=list)
    evidence_ids: list[Id] = Field(default_factory=list)
    missing_fields: list[MeasurementField] = Field(default_factory=list)


class RunState(Schema):
    question: Question
    mode: Literal["agent", "rag", "no-feedback"]
    provider: str
    model: str | None = None
    limits: Limits
    plan: Plan | None = None
    queries_run: list[str] = Field(default_factory=list)
    candidate_chunks: dict[Id, SearchHit] = Field(default_factory=dict)
    chunks_read: dict[Id, Chunk] = Field(default_factory=dict)
    evidence_records: dict[Id, EvidenceRecord] = Field(default_factory=dict)
    draft_claims: list[Claim] = Field(default_factory=list)
    supported_claims: list[Claim] = Field(default_factory=list)
    verifier_feedback: list[Feedback] = Field(default_factory=list)
    unresolved_questions: list[Feedback] = Field(default_factory=list)
    tool_count: dict[str, int] = Field(
        default_factory=lambda: {"search_sections": 0, "read_section": 0, "record_evidence": 0}
    )
    model_call_count: int = 0
    token_usage: list[TokenUsage | None] = Field(default_factory=list)
    review_round: int = 0
    stop_reason: str | None = None
    events: list[TraceEvent] = Field(default_factory=list)
    elapsed_ms: float = 0.0

    def log(self, role: Role, action: str, **details):
        status = details.pop("status", "ok")
        self.events.append(TraceEvent(
            sequence=len(self.events) + 1, role=role, action=action,
            status=status, round=self.review_round, **details,
        ))
