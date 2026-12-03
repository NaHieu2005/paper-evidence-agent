import csv
from io import StringIO
from pathlib import Path
import json

import pytest

from paper_evidence.research import DecisionPolicy, Proposal, research
from paper_evidence.study_data import StudySnapshot, TASKS, git_blob_id, import_results
from paper_evidence.study_report import export_study


@pytest.fixture(scope="module")
def snapshot():
    path = Path(__file__).resolve().parents[1] / "fixtures" / "nanobeir" / "snapshot.json"
    return StudySnapshot.model_validate_json(path.read_bytes())


@pytest.fixture(scope="module")
def artifacts(snapshot):
    return export_study(snapshot, 13)


def test_rankings_keep_dataset_revisions_separate(artifacts):
    analysis = json.loads(artifacts["analysis.json"])
    assert [len(group["models"]) for group in analysis["cohorts"].values()] == [34, 18]
    cohort_a = analysis["cohorts"]["C1"]
    cohort_b = analysis["cohorts"]["C2"]
    assert all(cohort_a["revisions"][task] != cohort_b["revisions"][task] for task in TASKS)
    first = analysis["results"]["C1"]["rankings"][0]
    second_cohort = analysis["results"]["C2"]["rankings"][0]
    assert first["model"][0] == "Qwen/Qwen3-Embedding-8B"
    assert second_cohort["model"][0] == "infly/inf-retriever-v1"
    assert round(float(first["mean"]), 5) == 0.71593
    assert round(float(second_cohort["mean"]), 5) == 0.72041

    rows = list(csv.DictReader(StringIO(artifacts["evidence.csv"])))
    assert len(rows) == 676
    assert len({(row["model"], row["model_revision"], row["task"]) for row in rows}) == 676
    assert len({(row["metric"], row["split"], row["subset"]) for row in rows}) == 1


def test_verifier_routes_to_the_missing_task_on_a_shared_budget(artifacts):
    trace = json.loads(artifacts["trace.json"])
    routed = next(event for event in trace["events"] if event["action"] == "route_to_researcher")
    assert routed["source_ids"] == ["score.NanoTouche2020Retrieval"]
    answer = json.loads(artifacts["evaluation.json"])["cases"][0]["runs"]
    assert answer["rag"]["evidence_coverage"] == {"verified": 624, "total": 676}
    assert answer["no-feedback"]["evidence_coverage"] == answer["rag"]["evidence_coverage"]
    assert not answer["rag"]["published_ranking"]
    assert not answer["no-feedback"]["published_ranking"]
    assert answer["agent"]["evidence_coverage"] == {"verified": 676, "total": 676}
    assert answer["agent"]["resources"]["read_section"] == 13
    assert answer["agent"]["answer_correct"]


def test_unsupported_requests_are_not_ranked(artifacts):
    cases = json.loads(artifacts["evaluation.json"])["cases"]
    assert len(cases) == 12
    unsupported = [case for case in cases if not case["supported_scope"]]
    assert len(unsupported) == 2
    for case in unsupported:
        for run in case["runs"].values():
            assert run["answer_correct"]
            assert not run["published_ranking"]
            assert run["stop_reason"] == "unsupported_protocol"


def test_import_checks_git_blob_and_published_protocol(tmp_path):
    path = "results/example__model/revision/NanoSciFactRetrieval.json"
    file = tmp_path / path
    file.parent.mkdir(parents=True)
    content = json.dumps({
        "dataset_revision": "b" * 40,
        "task_name": "NanoSciFactRetrieval",
        "mteb_version": "2.26.30",
        "scores": {"train": [{"hf_subset": "default", "ndcg_at_10": 0.5}]},
    }).encode("utf-8")
    blob_ids = {path: git_blob_id(content)}
    file.write_bytes(content)
    snapshot = import_results(tmp_path, "a" * 40, blob_ids)
    assert snapshot.scores[0].value == 0.5
    file.write_bytes(content.replace(b"0.5", b"0.6"))
    with pytest.raises(ValueError, match="pinned Git snapshot"):
        import_results(tmp_path, "a" * 40, blob_ids)


@pytest.mark.parametrize(("cohort", "decision", "candidates", "stable"), [
    ("C1", "shortlist", ["M01", "M02", "M03"], 8),
    ("C2", "prioritize_one", ["M01"], 13),
])
def test_research_decision_depends_on_measured_stability_and_gap(snapshot, cohort, decision, candidates, stable):
    files = research(snapshot, cohort, DecisionPolicy())
    result = json.loads(files["decision.json"])
    assert result["verified_proposal"]["decision"] == decision
    assert result["verified_proposal"]["candidate_ids"] == candidates
    assert result["verification"]["status"] == "verified"
    assert result["model_calls"] == 0
    trace = json.loads(files["trace.json"])
    evaluator = next(event for event in trace["events"] if event["role"] == "evaluator")
    assert evaluator["leave_one_out_wins"] == stable


@pytest.mark.parametrize("corrects_proposal", [True, False])
def test_research_verifier_rejects_and_requests_a_revision(snapshot, corrects_proposal):
    class StubProposer:
        name = "test-provider"
        model = "test-model"
        semantic_review = False

        def complete(self, role, instructions, payload, schema):
            feedback = payload["verifier_feedback"]
            if feedback:
                assert feedback["status"] == "rejected"
                assert "decision_does_not_match_policy" in feedback["reason_codes"]
            if feedback and corrects_proposal:
                return Proposal(
                    decision="shortlist", candidate_ids=payload["shortlist_ids"], experiment="paired_comparison",
                ), None
            return Proposal(
                decision="prioritize_one", candidate_ids=["CROSS-COHORT"], experiment="validate_priority",
            ), None

    files = research(snapshot, "C1", DecisionPolicy(), provider=StubProposer())
    result = json.loads(files["decision.json"])
    assert result["model_calls"] == 2
    verdicts = [
        event for event in json.loads(files["trace.json"])["events"]
        if event["action"] == "verify_recommendation"
    ]
    assert verdicts[0]["status"] == "rejected"
    assert verdicts[0]["unexpected_candidate_ids"] == ["CROSS-COHORT"]
    if corrects_proposal:
        assert verdicts[1]["status"] == "verified"
        assert result["verified_proposal"]["candidate_ids"] == ["M01", "M02", "M03"]
    else:
        assert verdicts[1]["status"] == "rejected"
        assert result["verified_proposal"] is None
