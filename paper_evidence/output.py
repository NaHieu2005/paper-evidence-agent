"""Markdown and JSON artifacts with a common schema for every workflow."""

import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from .evidence import field_key
from .schema import Corpus, RunState, TokenUsage


REPORT_FIELDS = ("method", "metric", "value", "direction", "unit", "scope", "baseline", "conditions", "experiment")
COMPARISON_FIELDS = ("metric", "unit", "scope", "direction", "baseline", "conditions")


def json_text(data) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def md(text: str) -> str:
    text = " ".join(text.split())
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("|", "&#124;")
    return re.sub(r"([\\`*_[\]])", r"\\\1", text)


def counts(state: RunState) -> dict:
    usage = {}
    for key in TokenUsage.model_fields:
        observed = [getattr(item, key) for item in state.token_usage if item and getattr(item, key) is not None]
        usage[key] = sum(observed) if observed else None
        usage[f"{key}_calls"] = len(observed)
    return {
        **state.tool_count,
        "model_calls": state.model_call_count,
        "review_rounds": state.review_round,
        "elapsed_ms": state.elapsed_ms,
        "source_words_read": sum(len(chunk.text.split()) for chunk in state.chunks_read.values()),
        "usage": usage,
    }


def cite(ids) -> str:
    return " ".join(f"[{key}](#{key.lower()})" for key in dict.fromkeys(ids))


def report(state: RunState, corpus: Corpus) -> str:
    lines = ["# Paper Evidence Agent report", ""]
    if corpus.kind == "synthetic":
        lines += ["> Synthetic fixture. All studies, methods and measurements in this report are simulated.", ""]
    lines += [f"**Question** — {md(state.question)}", "", "## Reported findings", ""]
    if not state.supported_claims:
        lines += ["Insufficient evidence for a supported empirical finding.", ""]
    else:
        lines += [
            "Each row records a result as reported in its cited source. The value retains the reported form.",
            "",
            "| " + " | ".join(field.title() for field in REPORT_FIELDS) + " |",
            "| " + " | ".join("---" for _ in REPORT_FIELDS) + " |",
        ]
        for claim in state.supported_claims:
            cells = []
            for field in REPORT_FIELDS:
                value = getattr(claim.measurement, field)
                cells.append(f"{md(value)} {cite(claim.citations[field])}" if value else "Unknown")
            lines.append("| " + " | ".join(cells) + " |")
        lines.append("")

    lines += ["## Comparison limits", ""]
    if len(state.supported_claims) < 2:
        lines.append("A direct comparison requires at least two supported measurements.")
    else:
        buckets = {}
        for claim in state.supported_claims:
            signature = tuple(
                field_key(getattr(claim.measurement, field) or "") for field in COMPARISON_FIELDS
            )
            buckets.setdefault(signature, []).append(claim.measurement)
        for measurements in buckets.values():
            first = measurements[0]
            context = ", ".join(
                f"{field} = {md(getattr(first, field) or 'unknown')}" for field in COMPARISON_FIELDS
            )
            label = ", ".join(md(measurement.method) for measurement in measurements)
            lines.append(f"- {label} — {context}.")
        if len(buckets) > 1:
            lines.append("")
            differences = [
                field for index, field in enumerate(COMPARISON_FIELDS)
                if len({signature[index] for signature in buckets}) > 1
            ]
            lines.append(
                f"The groups differ in {', '.join(differences)} and cannot be ranked directly."
            )
        else:
            lines += ["", "Check equivalence of experimental conditions before comparing magnitudes."]
    lines += ["", "## Open questions", ""]
    for item in state.unresolved_questions:
        references = cite(key for key in item.evidence_ids if key in state.evidence_records)
        prefix = "Insufficient evidence" if item.status == "needs_evidence" else "Unverified finding"
        lines.append(f"- {prefix} — {md(item.reason)} {references}".rstrip())
    if not state.unresolved_questions:
        lines.append("No unresolved questions were recorded for the findings above.")

    ids = dict.fromkeys(
        key
        for claim in state.supported_claims
        for group in claim.citations.values()
        for key in group
    )
    sources = dict.fromkeys([
        *ids, *(key for item in state.unresolved_questions for key in item.evidence_ids
                if key in state.evidence_records),
    ])
    lines += ["", "## Evidence index", ""]
    for key in sources:
        record = state.evidence_records[key]
        source = record.source
        location = f"p. {source.page}" if source.page else md(source.section)
        provenance = f" · DOI {md(source.doi)}" if source.doi else ""
        provenance += f" · {md(source.url)}" if source.url else ""
        lines.append(
            f"- <a id=\"{key.lower()}\"></a>**{key}** · {md(source.title)} · "
            f"{location} · `{source.chunk_id}`{provenance}"
        )
        lines.extend(f"  > {md(quote_line)}" for quote_line in record.quote.splitlines())
    if not sources:
        lines.append("No evidence was cited.")
    return "\n".join(lines) + "\n"


def run_artifacts(state: RunState, corpus: Corpus) -> dict[str, str]:
    metadata = {
        "corpus_kind": corpus.kind, "mode": state.mode, "provider": state.provider, "model": state.model,
        "question": state.question,
    }
    return {
        "report.md": report(state, corpus),
        "evidence.json": json_text({
            **metadata,
            "records": [item.model_dump() for item in state.evidence_records.values()],
            "findings": [item.model_dump() for item in state.supported_claims],
            "open_questions": [item.model_dump() for item in state.unresolved_questions],
        }),
        "trace.json": json_text({
            **metadata, "limits": state.limits.model_dump(), "counts": counts(state),
            "stop_reason": state.stop_reason,
            "events": [item.model_dump(mode="json", exclude_none=True) for item in state.events],
        }),
    }


def publish(destination: Path, artifacts: dict[str, str]):
    if destination.exists():
        raise FileExistsError(f"output already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".paper-evidence-", dir=destination.parent) as temp:
        staging = Path(temp) / "artifacts"
        staging.mkdir()
        for filename, content in artifacts.items():
            path = staging / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8", newline="\n")
        if destination.exists():
            raise FileExistsError(f"output already exists: {destination}")
        staging.rename(destination)
