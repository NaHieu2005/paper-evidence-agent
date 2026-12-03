"""Deterministic decisions for the bundled synthetic fixture."""

from collections import defaultdict
import re

from .schema import (
    CORE_FIELDS, BatchAnswer, Claim, Draft, Measurement, Plan, RecordEvidence,
    ResearchDecision, Role,
)


DEMO_QUESTION = (
    "Which methods reduce encrypted update size in federated learning, and can we directly "
    "compare the communication overhead and round latency results?"
)
MISSING_QUESTION = "What baseline did SparseLock use for its encrypted upload size reduction?"
METHODS = {
    "packed updates": "Packed Updates",
    "fastsum": "FastSum",
    "sparselock": "SparseLock",
}
FIELD_LINE = re.compile(r"^- ([A-Za-z]+): (.+)$", re.MULTILINE)


def target_methods(question: str) -> set[str]:
    query = question.casefold()
    if re.search(r"\b(energy|joules?|accuracy|throughput|fairness|emissions)\b", query):
        return set()
    selected = {name for key, name in METHODS.items() if key in query}
    if selected:
        return selected
    if "encrypted update" in query and "federated learning" in query:
        return {"Packed Updates", "FastSum"} if "round latency" in query else {"Packed Updates", "SparseLock"}
    return set()


def make_plan(question: str) -> Plan:
    fields = list(CORE_FIELDS)
    if "baseline" in question.casefold() or "reduc" in question.casefold():
        fields.append("baseline")
    return Plan.model_validate({
        "tasks": [{"task_id": "Q1", "question": question, "required_fields": fields}],
    })


def extract(section: dict, methods: set[str]) -> RecordEvidence | None:
    matches = list(FIELD_LINE.finditer(section["text"]))
    if not matches:
        return None
    fields = {
        match[1].casefold(): match[2] for match in matches
        if match[1].casefold() in Measurement.model_fields
    }
    if fields.get("method") not in methods:
        return None
    return RecordEvidence(
        action="record_evidence", chunk_id=section["chunk_id"],
        quote=section["text"][matches[0].start():matches[-1].end()],
        measurement=Measurement.model_validate(fields),
    )


def make_draft(records: list[dict]) -> Draft:
    groups = defaultdict(list)
    for record in records:
        measurement = record["measurement"]
        groups[(measurement["method"], measurement["experiment"])].append(record)

    claims = []
    for group in groups.values():
        if not any(record["measurement"]["value"] for record in group):
            continue
        values, citations = {}, {}
        for record in group:
            for field, value in record["measurement"].items():
                if value is None:
                    continue
                values.setdefault(field, value)
                if values[field] == value:
                    citations.setdefault(field, []).append(record["evidence_id"])
        claims.append(Claim(
            claim_id=f"C{len(claims) + 1}", task_id="Q1",
            measurement=Measurement.model_validate(values), citations=citations,
        ))
    return Draft(claims=claims)


def decide_action(payload: dict) -> dict:
    methods = target_methods(payload["question"])
    if not methods:
        return {"action": "finish"}
    remaining = payload["remaining"]
    read = {section["chunk_id"]: section for section in payload["read_sections"]}
    processed = {record["source"]["chunk_id"] for record in payload["evidence"]}
    for section in read.values():
        if section["chunk_id"] not in processed and remaining["record_evidence"]:
            record = extract(section, methods)
            if record:
                return record.model_dump()

    actions = payload["actions_this_round"]
    searches = [event for event in actions if event["action"] == "search_sections"]
    if not searches and remaining["search_sections"] and remaining["read_section"]:
        if payload["review_round"]:
            hints = [item["search_hint"] for item in payload["feedback"] if item["search_hint"]]
            hint = hints[0] if hints else payload["question"]
            if hint in payload["queries_run"]:
                hint += " protocol comparator"
            return {"action": "search_sections", "query": hint, "top_k": 2}

        query = " ".join(sorted(methods))
        query += " communication round latency" if len(methods) > 1 else " measurement result"
        return {"action": "search_sections", "query": query, "top_k": 2}

    # Only read the candidates returned for this round's question or feedback.
    if searches and remaining["read_section"]:
        for chunk_id in searches[-1]["source_ids"]:
            if chunk_id not in read:
                return {"action": "read_section", "chunk_id": chunk_id}
    return {"action": "finish"}


class FixtureProvider:
    name = "offline"
    model = None
    semantic_review = False

    def complete(self, role, instructions, payload, schema):
        if role == Role.PLANNER:
            result = make_plan(payload["question"])
        elif role == Role.RESEARCHER:
            result = ResearchDecision.model_validate({"decision": decide_action(payload)})
        elif role == Role.WRITER:
            result = make_draft(payload["evidence"])
        elif role == Role.BASELINE:
            methods = target_methods(payload["question"])
            records = [
                record for section in payload["read_sections"] if (record := extract(section, methods))
            ][:payload["record_limit"]]
            draft = make_draft([
                {
                    "evidence_id": f"E{index}", "measurement": record.measurement.model_dump(),
                }
                for index, record in enumerate(records, 1)
            ])
            result = BatchAnswer(plan=make_plan(payload["question"]), records=records, draft=draft)
        else:
            raise ValueError(f"unexpected offline role: {role}")
        return schema.model_validate(result.model_dump()), None
