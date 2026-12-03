"""Frozen, label-based comparison of three retrieval workflows."""

from hashlib import sha256
from itertools import chain

from pydantic import Field, model_validator

from .evidence import audit_citations, field_key
from .output import counts, json_text, md
from .schema import Corpus, Id, Measurement, RunState, Schema, Question


class BenchmarkCase(Schema):
    case_id: Id
    question: Question
    enough_evidence: bool
    # Each expected section maps to the fields and literal values it supports.
    evidence: dict[Id, Measurement]
    findings: list[Measurement]

    @model_validator(mode="after")
    def label_consistency(self):
        if self.enough_evidence != bool(self.findings):
            raise ValueError("case sufficiency must agree with its labeled findings")
        if self.enough_evidence and not self.evidence:
            raise ValueError("a supported case needs labeled sources")
        return self


class BenchmarkSuite(Schema):
    suite_id: Id
    corpus_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    cases: list[BenchmarkCase] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_cases(self):
        if len({case.case_id for case in self.cases}) != len(self.cases):
            raise ValueError("duplicate benchmark case ID")
        return self


def digest(data: Schema) -> str:
    return sha256(data.model_dump_json().encode("utf-8")).hexdigest()


def measurement_key(measurement: Measurement) -> dict[str, str]:
    return {field: field_key(value) for field, value in measurement.model_dump(exclude_none=True).items()}


def score(case: BenchmarkCase, state: RunState) -> dict:
    gold_fields = {
        (source, field, value) for source, measurement in case.evidence.items()
        for field, value in measurement_key(measurement).items()
    }
    records = state.evidence_records
    collected_fields = {
        (record.source.chunk_id, field, value) for record in records.values()
        for field, value in measurement_key(record.measurement).items()
    }
    published_fields = {
        (records[evidence_id].source.chunk_id, field, field_key(getattr(claim.measurement, field)))
        for claim in state.supported_claims
        for field, ids in claim.citations.items() for evidence_id in ids
    }
    collected_sources = {record.source.chunk_id for record in records.values()}
    published_sources = {source for source, _, _ in published_fields}
    audits = [audit_citations(claim, state) for claim in state.draft_claims]
    quote_attempts = [
        event for event in state.events if event.action == "record_evidence" and event.evidence_ids
    ]
    gold_findings = [measurement_key(finding) for finding in case.findings]
    found = [measurement_key(claim.measurement) for claim in state.supported_claims]
    unsupported = [finding for finding in found if finding not in gold_findings]
    abstained = not found and bool(state.unresolved_questions)
    return {
        "source_coverage": {
            "read": len(set(state.chunks_read) & case.evidence.keys()),
            "collected": len(collected_sources & case.evidence.keys()),
            "published": len(published_sources & case.evidence.keys()),
            "total": len(case.evidence),
        },
        "field_coverage": {
            "collected": len(collected_fields & gold_fields),
            "published": len(published_fields & gold_fields), "total": len(gold_fields),
        },
        "draft_citations": {
            "invalid": sum(audit.invalid_pointers for audit in audits),
            "total": sum(audit.pointers for audit in audits),
            "uncited_fields": sum(audit.uncited_fields for audit in audits),
        },
        "attempted_quotes": {
            "invalid": sum(event.reason_code in {"invalid_quote", "unread_source"} for event in quote_attempts),
            "total": len(quote_attempts),
        },
        "published_findings": {
            "unsupported": len(unsupported), "total": len(found), "unsupported_measurements": unsupported,
            "gold_found": sum(gold in found for gold in gold_findings), "gold_total": len(gold_findings),
        },
        "abstained": abstained,
        "sufficiency_correct": any(gold in found for gold in gold_findings) if case.enough_evidence else abstained,
        "chunks_read": list(state.chunks_read),
        "published_sources": sorted(published_sources),
        "stop_reason": state.stop_reason,
        "resources": counts(state),
    }


def benchmark(workflow, corpus: Corpus, suite: BenchmarkSuite) -> dict[str, str]:
    corpus_hash = digest(corpus)
    if corpus_hash != suite.corpus_sha256:
        raise ValueError("benchmark corpus does not match the frozen suite SHA-256")
    known_ids = {chunk.chunk_id for chunk in corpus.chunks}
    if set(chain.from_iterable(case.evidence.keys() for case in suite.cases)) - known_ids:
        raise ValueError("benchmark references unknown chunk IDs")

    modes = ("rag", "no-feedback", "agent")
    results = []
    for case in suite.cases:
        result = case.model_dump()
        result["runs"] = {
            mode: score(case, workflow.run(case.question, mode)) for mode in modes
        }
        results.append(result)

    summary = {}
    for mode in modes:
        rows = [case["runs"][mode] for case in results]
        insufficient = [case["runs"][mode] for case in results if not case["enough_evidence"]]
        summary[mode] = {
            "source_coverage": total(rows, "source_coverage", "read", "collected", "published", "total"),
            "field_coverage": total(rows, "field_coverage", "collected", "published", "total"),
            "draft_citations": total(rows, "draft_citations", "invalid", "total", "uncited_fields"),
            "attempted_quotes": total(rows, "attempted_quotes", "invalid", "total"),
            "published_findings": total(rows, "published_findings", "unsupported", "total", "gold_found", "gold_total"),
            "correct_insufficient_abstentions": {
                "correct": sum(row["abstained"] for row in insufficient), "total": len(insufficient),
            },
            "resources": {
                **total(rows, "resources", "search_sections", "read_section", "record_evidence",
                        "model_calls", "source_words_read"),
                "elapsed_ms": round(sum(row["resources"]["elapsed_ms"] for row in rows), 3),
            },
        }

    evaluation = {
        "suite_id": suite.suite_id, "suite_sha256": digest(suite), "corpus_sha256": corpus_hash,
        "corpus_kind": corpus.kind, "provider": workflow.provider.name,
        "model": workflow.provider.model, "limits": workflow.limits.model_dump(),
        "cases": results, "summary": summary,
    }
    return {"evaluation.json": json_text(evaluation), "evaluation.md": evaluation_markdown(evaluation)}


def total(rows: list[dict], group: str, *keys: str) -> dict:
    return {key: sum(row[group][key] for row in rows) for key in keys}


def fraction(metric: dict, numerator: str, denominator: str = "total") -> str:
    suffix = "" if metric[denominator] else " (n/a)"
    return f"{metric[numerator]}/{metric[denominator]}{suffix}"


def evaluation_markdown(data: dict) -> str:
    lines = ["# Benchmark results", ""]
    if data["corpus_kind"] == "synthetic":
        lines += [
            "Synthetic corpus. Offline runs test workflow behavior. LLM runs on this suite would measure performance on a toy corpus.",
            "",
        ]
    lines += [
        f"Provider **{md(data['provider'])}** · {len(data['cases'])} questions · "
        f"shared maximum of {data['limits']['reads']} read sections per question.",
        "",
        "Every system uses BM25 and the same deterministic citation gate. RAG makes one search and "
        "one answer call. The two agent variants share the review path. Only the full agent can search again after review.",
        "",
        "Coverage uses labeled section IDs and (section, field, normalized value) triples. "
        "The tables show counts as numerator/denominator. A zero denominator means the metric is inapplicable.",
        "",
        "| System | Sections read | Fields collected | Fields published | Invalid draft citations | Invalid quotes | Unsupported results | Correct abstentions | Search / read / provider calls | Total ms |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for mode, row in data["summary"].items():
        resource = row["resources"]
        lines.append(
            f"| {mode} | {fraction(row['source_coverage'], 'read')} | "
            f"{fraction(row['field_coverage'], 'collected')} | {fraction(row['field_coverage'], 'published')} | "
            f"{fraction(row['draft_citations'], 'invalid')} | {fraction(row['attempted_quotes'], 'invalid')} | "
            f"{fraction(row['published_findings'], 'unsupported')} | "
            f"{fraction(row['correct_insufficient_abstentions'], 'correct')} | "
            f"{resource['search_sections']} / {resource['read_section']} / {resource['model_calls']} | "
            f"{resource['elapsed_ms']:.3f} |"
        )

    lines += [
        "", "## Per question", "",
        "| Case | System | Sections read | Fields collected | Fields published | Invalid citations / quotes | Gold results found | Unsupported | Abstained | Search / read / provider calls | ms |",
        "|---|---|---:|---:|---:|---|---:|---:|---|---:|---:|",
    ]
    for case in data["cases"]:
        for mode, row in case["runs"].items():
            resource = row["resources"]
            findings = row["published_findings"]
            lines.append(
                f"| {case['case_id']} | {mode} | {fraction(row['source_coverage'], 'read')} | "
                f"{fraction(row['field_coverage'], 'collected')} | {fraction(row['field_coverage'], 'published')} | "
                f"{fraction(row['draft_citations'], 'invalid')} · {fraction(row['attempted_quotes'], 'invalid')} | "
                f"{fraction(findings, 'gold_found', 'gold_total')} | {fraction(findings, 'unsupported')} | "
                f"{'yes' if row['abstained'] else 'no'} | "
                f"{resource['search_sections']} / {resource['read_section']} / {resource['model_calls']} | "
                f"{resource['elapsed_ms']:.3f} |"
            )
    lines += [
        "",
        "The JSON includes section IDs, stop reasons, sufficiency by question, evidence record calls, "
        "source word counts and token usage when provided. Unsupported results are published measurements "
        "without an exact normalized label match and can be audited against the frozen labels.",
    ]
    return "\n".join(lines) + "\n"
