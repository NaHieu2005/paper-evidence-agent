"""Allowlisted tools and deterministic provenance checks."""

from dataclasses import dataclass
import re

from .corpus import Retriever, query_key
from .schema import (
    CORE_FIELDS, Claim, EvidenceRecord, Feedback, MeasurementField, ReadSection,
    RecordEvidence, Role, RunState, SearchSections,
)


def normalize_quote(text: str) -> str:
    return " ".join(text.split())


def field_key(text: str) -> str:
    return normalize_quote(text).casefold()


def literal_value(value: str, quote: str) -> bool:
    key = field_key(value)
    if key in {"unknown", "n/a", "null", "unspecified", "not reported"}:
        return False
    return bool(re.search(rf"(?<!\w){re.escape(key)}(?!\w)", field_key(quote)))


def valid_quote(record: EvidenceRecord, state: RunState) -> bool:
    chunk = state.chunks_read.get(record.source.chunk_id)
    return (
        chunk is not None and record.source == chunk.source()
        and normalize_quote(record.quote) in normalize_quote(chunk.text)
    )


def valid_fields(record: EvidenceRecord) -> bool:
    values = [value for value in record.measurement.model_dump().values() if value is not None]
    return bool(values) and all(literal_value(value, record.quote) for value in values)


def valid_record(record: EvidenceRecord, state: RunState) -> bool:
    return valid_quote(record, state) and valid_fields(record)


class ResearchTools:
    def __init__(self, state: RunState, retriever: Retriever, role: Role):
        self.state = state
        self.retriever = retriever
        self.role = role

    def search_sections(self, args: SearchSections) -> bool:
        state = self.state
        key = query_key(args.query)
        reason = None
        if not key:
            reason = "empty_query"
        elif any(query_key(previous) == key for previous in state.queries_run):
            reason = "duplicate_query"
        elif state.tool_count[args.action] >= state.limits.searches:
            reason = "search_budget"
        if reason:
            state.log(self.role, args.action, status="denied", reason_code=reason, query=args.query)
            return False
        state.tool_count[args.action] += 1
        state.queries_run.append(args.query)
        hits = self.retriever.search(args.query, args.top_k)
        new_hits = [hit for hit in hits if hit.chunk_id not in state.candidate_chunks]
        state.candidate_chunks.update((hit.chunk_id, hit) for hit in new_hits)
        state.log(
            self.role, args.action, query=args.query,
            source_ids=[hit.chunk_id for hit in hits],
            reason_code=None if new_hits else "no_new_candidates",
        )
        return bool(new_hits)

    def read_section(self, args: ReadSection) -> bool:
        state = self.state
        key = args.chunk_id
        reason = None
        if key not in state.candidate_chunks:
            reason = "unknown_candidate"
        elif key in state.chunks_read:
            reason = "duplicate_read"
        elif state.tool_count[args.action] >= state.limits.reads:
            reason = "read_budget"
        if reason:
            state.log(self.role, args.action, status="denied", reason_code=reason, source_ids=[key])
            return False
        state.tool_count[args.action] += 1
        state.chunks_read[key] = self.retriever.read(key)
        state.log(self.role, args.action, source_ids=[key])
        return True

    def record_evidence(self, args: RecordEvidence) -> bool:
        state = self.state
        key = args.chunk_id
        if state.tool_count[args.action] >= state.limits.records:
            state.log(
                self.role, args.action, status="denied", reason_code="record_budget", source_ids=[key]
            )
            return False

        state.tool_count[args.action] += 1
        evidence_id = f"E{state.tool_count[args.action]}"
        chunk = state.chunks_read.get(key)
        if chunk is None:
            state.log(
                self.role, args.action, status="denied", reason_code="unread_source",
                source_ids=[key], evidence_ids=[evidence_id],
            )
            return False
        record = EvidenceRecord(
            evidence_id=evidence_id, source=chunk.source(),
            quote=args.quote, measurement=args.measurement,
        )
        reason = None
        if not valid_quote(record, state):
            reason = "invalid_quote"
        elif not valid_fields(record):
            reason = "unquoted_fields"
        elif any(
            other.source.chunk_id == key
            and normalize_quote(other.quote) == normalize_quote(record.quote)
            and other.measurement == record.measurement
            for other in state.evidence_records.values()
        ):
            reason = "duplicate_evidence"
        if reason:
            state.log(
                self.role, args.action, status="denied", reason_code=reason,
                source_ids=[key], evidence_ids=[evidence_id],
            )
            return False
        state.evidence_records[evidence_id] = record
        state.log(self.role, args.action, source_ids=[key], evidence_ids=[evidence_id])
        return True


@dataclass
class CitationAudit:
    pointers: int = 0
    invalid_pointers: int = 0
    uncited_fields: int = 0


def audit_citations(claim: Claim, state: RunState) -> CitationAudit:
    audit = CitationAudit()
    for field, value in claim.measurement.model_dump().items():
        ids = claim.citations.get(field, [])
        if value is not None and not ids:
            audit.uncited_fields += 1
        for evidence_id in ids:
            audit.pointers += 1
            record = state.evidence_records.get(evidence_id)
            extracted = getattr(record.measurement, field) if record else None
            if (
                value is None or extracted is None
                or field_key(value) != field_key(extracted)
                or not valid_record(record, state)
            ):
                audit.invalid_pointers += 1
    return audit


def check_claim(claim: Claim, state: RunState) -> Feedback | None:
    tasks = {task.task_id: task for task in state.plan.tasks}
    ids = list(dict.fromkeys(item for group in claim.citations.values() for item in group))
    records = [state.evidence_records[item] for item in ids if item in state.evidence_records]
    sources = list(dict.fromkeys(record.source.chunk_id for record in records))
    context = dict(task_id=claim.task_id, claim_id=claim.claim_id, evidence_ids=ids, source_ids=sources)

    if claim.task_id not in tasks:
        return Feedback(
            **context, status="rejected", code="unknown_task", reason="Claim references an unknown task."
        )
    audit = audit_citations(claim, state)
    if audit.invalid_pointers or audit.uncited_fields:
        return Feedback(
            **context, status="rejected", code="invalid_citation",
            reason="At least one field lacks a valid citation to a matching quotation in a read section.",
        )
    if len(sources) > 1:
        experiments = {field_key(record.measurement.experiment or "") for record in records}
        methods = {field_key(record.measurement.method or "") for record in records}
        documents = {record.source.document_id for record in records}
        if (
            len(documents) != 1 or "" in experiments or len(experiments) != 1
            or "" in methods or len(methods) != 1
        ):
            return Feedback(
                **context, status="rejected", code="incompatible_experiments",
                reason="The cited sections need a shared method and experiment within one document.",
            )

    required: list[MeasurementField] = list(dict.fromkeys([
        *CORE_FIELDS, *tasks[claim.task_id].required_fields,
    ]))
    if claim.measurement.direction:
        required = list(dict.fromkeys([*required, "baseline"]))
    missing = [field for field in required if getattr(claim.measurement, field) is None]
    if not missing:
        return None
    label = claim.measurement.method or tasks[claim.task_id].question
    return Feedback(
        **context, status="needs_evidence", code="missing_fields", missing_fields=missing,
        reason=f"{label} is missing required evidence for {', '.join(missing)}.",
        search_hint=f"{label} {' '.join(missing)} experimental setup",
    )
