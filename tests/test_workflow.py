from pathlib import Path

import pytest

from paper_evidence.corpus import BM25, ingest
from paper_evidence.evidence import ResearchTools, audit_citations, check_claim, normalize_quote
from paper_evidence.offline import DEMO_QUESTION, MISSING_QUESTION, FixtureProvider, make_plan
from paper_evidence.output import report
from paper_evidence.schema import (
    Claim, Limits, Measurement, ReadSection, RecordEvidence, Role, RunState, SearchSections,
)
from paper_evidence.workflow import Workflow


@pytest.fixture
def corpus():
    root = Path(__file__).resolve().parents[1]
    return ingest(root / "fixtures" / "hefl", synthetic=True)


def test_review_drives_a_new_query_and_two_source_citations(corpus):
    run = Workflow(BM25(corpus), FixtureProvider(), Limits(reads=3)).run(DEMO_QUESTION)
    events = run.events
    gap = next(event for event in events if event.reason_code == "missing_fields")
    route = next(event for event in events if event.action == "route_to_researcher")
    targeted = next(event for event in events if event.round == 1 and event.action == "search_sections")
    read = next(event for event in events if event.round == 1 and event.action == "read_section")
    revise = next(event for event in events if event.round == 1 and event.role == Role.WRITER)
    assert gap.missing_fields == ["baseline"]
    assert gap.sequence < route.sequence < targeted.sequence < read.sequence < revise.sequence
    assert "Packed Updates" in targeted.query and "baseline" in targeted.query
    assert targeted.query != run.queries_run[0]
    assert read.source_ids == ["packed.experimental-setup.1"]
    claim = next(claim for claim in run.supported_claims if claim.measurement.method == "Packed Updates")
    assert claim.measurement.baseline == "dense CKKS ciphertexts without packing"
    assert run.evidence_records[claim.citations["value"][0]].source.chunk_id == "packed.results.1"
    assert run.evidence_records[claim.citations["baseline"][0]].source.chunk_id == "packed.experimental-setup.1"
    assert run.tool_count["read_section"] == 3
    rendered = report(run, corpus)
    assert "40%" in rendered
    assert "dense CKKS ciphertexts without packing" in rendered
    assert "packed.experimental-setup.1" in rendered
    assert "cannot be ranked directly" in rendered
    assert "client upload per round" in rendered and "end-to-end round" in rendered


def test_unresolved_baseline_stops_without_new_evidence(corpus):
    run = Workflow(BM25(corpus), FixtureProvider(), Limits()).run(MISSING_QUESTION)
    assert run.stop_reason == "no_new_evidence"
    assert run.review_round == 1
    assert run.supported_claims == []
    assert run.unresolved_questions[0].missing_fields == ["baseline"]
    assert any(chunk.section == "Pilot notes" for chunk in run.chunks_read.values())
    rendered = report(run, corpus)
    findings = rendered.split("## Reported findings")[1].split("## Comparison limits")[0]
    assert "Insufficient evidence" in findings and "25%" not in findings
    assert "SparseLock is missing required evidence for baseline" in rendered


@pytest.mark.parametrize("mode", ["agent", "rag", "no-feedback"])
def test_out_of_corpus_abstention(corpus, mode):
    run = Workflow(BM25(corpus), FixtureProvider(), Limits()).run(
        "How much energy in joules does Pack-A consume?", mode,
    )
    assert not run.supported_claims
    assert run.unresolved_questions
    assert not run.evidence_records


@pytest.mark.parametrize(("limits", "reason"), [
    (Limits(reviews=0), "review_budget"),
    (Limits(model_calls=3), "model_budget"),
    (Limits(records=2), "record_budget"),
])
def test_budget_limits(corpus, limits, reason):
    run = Workflow(BM25(corpus), FixtureProvider(), limits).run(DEMO_QUESTION)
    assert run.stop_reason == reason
    assert run.model_call_count <= limits.model_calls
    assert run.tool_count["record_evidence"] <= limits.records
    assert run.review_round == 0


def test_rag_reads_full_allowed_batch_and_ablation_excludes_feedback(corpus):
    workflow = Workflow(BM25(corpus), FixtureProvider(), Limits(reads=3))
    rag = workflow.run(DEMO_QUESTION, "rag")
    ablation = workflow.run(DEMO_QUESTION, "no-feedback")
    assert rag.tool_count["search_sections"] == rag.model_call_count == 1
    assert rag.tool_count["read_section"] == 3
    assert list(rag.chunks_read) == [hit.chunk_id for hit in BM25(corpus).search(DEMO_QUESTION, 3)]
    assert ablation.stop_reason == "feedback_disabled"
    assert ablation.review_round == 0
    assert len(rag.supported_claims) == len(ablation.supported_claims) == 1


def test_tools_enforce_quote_source_and_duplicate_constraints(corpus):
    state = RunState(question=DEMO_QUESTION, mode="agent", provider="offline", limits=Limits(reads=1))
    state.plan = make_plan(state.question)
    tools = ResearchTools(state, BM25(corpus), Role.RESEARCHER)
    key = "packed.results.1"
    read = ReadSection(action="read_section", chunk_id=key)
    assert not tools.read_section(read)
    assert tools.search_sections(SearchSections(action="search_sections", query="Packed Updates", top_k=4))
    assert not tools.search_sections(SearchSections(action="search_sections", query="updates and PACKED", top_k=4))
    assert tools.read_section(read)
    assert not tools.read_section(read)
    assert not tools.read_section(ReadSection(action="read_section", chunk_id="packed.experimental-setup.1"))
    assert state.events[-1].reason_code == "read_budget"

    assert not tools.record_evidence(RecordEvidence(
        action="record_evidence", chunk_id="packed.experimental-setup.1",
        quote="dense CKKS ciphertexts without packing", measurement=Measurement(baseline="dense CKKS ciphertexts without packing"),
    ))
    assert not tools.record_evidence(RecordEvidence(
        action="record_evidence", chunk_id=key, quote="A fictitious 70%",
        measurement=Measurement(value="70%"),
    ))
    assert not tools.record_evidence(RecordEvidence(
        action="record_evidence", chunk_id=key, quote="- Value: 40%",
        measurement=Measurement(value="0%"),
    ))
    args = RecordEvidence(
        action="record_evidence", chunk_id=key, quote="- Value:\t40%   \n - Direction: reduction",
        measurement=Measurement(value="40%", direction="reduction"),
    )
    assert tools.record_evidence(args)
    assert not tools.record_evidence(args)
    assert normalize_quote("A\tB\n C") == "A B C"
    assert list(state.evidence_records) == ["E4"]
    assert state.events[-1].reason_code == "duplicate_evidence"


def test_nonexistent_citation_and_fabricated_quote_are_rejected(corpus):
    state = Workflow(BM25(corpus), FixtureProvider(), Limits(reads=3)).run(DEMO_QUESTION)
    claim = next(item for item in state.supported_claims if item.measurement.method == "Packed Updates")
    citations = dict(claim.citations, baseline=["E999"])
    invalid = Claim(claim_id="bad", task_id=claim.task_id, measurement=claim.measurement, citations=citations)
    assert audit_citations(invalid, state).invalid_pointers == 1
    assert check_claim(invalid, state).code == "invalid_citation"
    evidence_id = claim.citations["baseline"][0]
    state.evidence_records[evidence_id].quote = "fabricated quotation"
    assert check_claim(claim, state).code == "invalid_citation"


def test_a_different_experiment_cannot_supply_the_baseline(corpus):
    state = Workflow(BM25(corpus), FixtureProvider(), Limits(reads=3)).run(DEMO_QUESTION)
    packed = next(item for item in state.supported_claims if item.measurement.method == "Packed Updates")
    fast = next(item for item in state.supported_claims if item.measurement.method == "FastSum")
    claim = Claim(
        claim_id="wrong-comparator", task_id=packed.task_id,
        measurement=packed.measurement.model_copy(update={"baseline": fast.measurement.baseline}),
        citations={**packed.citations, "baseline": fast.citations["baseline"]},
    )
    assert audit_citations(claim, state).invalid_pointers == 0
    assert check_claim(claim, state).code == "incompatible_experiments"
