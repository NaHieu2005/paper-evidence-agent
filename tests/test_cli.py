import json

from paper_evidence.__main__ import FIXTURE, main
from paper_evidence.offline import DEMO_QUESTION


def test_ingest_demo_and_benchmark_write_auditable_artifacts(tmp_path):
    snapshot = tmp_path / "index"
    assert main(["ingest", "--corpus", str(FIXTURE), "--output", str(snapshot)]) == 0
    corpus = snapshot / "corpus.json"
    assert json.loads(corpus.read_text(encoding="utf-8"))["kind"] == "synthetic"

    demo = tmp_path / "demo"
    assert main(["demo", "--output", str(demo)]) == 0
    assert set(path.name for path in demo.iterdir()) == {"report.md", "evidence.json", "trace.json"}
    evidence = json.loads((demo / "evidence.json").read_text(encoding="utf-8"))
    trace = json.loads((demo / "trace.json").read_text(encoding="utf-8"))
    assert trace["stop_reason"] == "resolved"
    assert evidence["corpus_kind"] == "synthetic"
    assert {row["measurement"]["value"] for row in evidence["findings"]} == {"40%", "18"}

    benchmark = tmp_path / "benchmark"
    assert main(["benchmark", "--index", str(corpus), "--output", str(benchmark)]) == 0
    evaluation = json.loads((benchmark / "evaluation.json").read_text(encoding="utf-8"))
    assert evaluation["provider"] == "offline"
    assert evaluation["limits"]["reads"] == 3
    result = evaluation["cases"][0]["runs"]
    assert result["agent"]["field_coverage"]["published"] == 17
    assert result["rag"]["field_coverage"]["published"] == result["no-feedback"]["field_coverage"]["published"] == 8
    assert all(row["resources"]["read_section"] <= 3 for row in result.values())


def test_existing_output_is_preserved(tmp_path):
    output = tmp_path / "existing"
    output.mkdir()
    report = output / "report.md"
    report.write_text("Existing output", encoding="utf-8")
    assert main(["run", "--question", DEMO_QUESTION, "--output", str(output)]) == 1
    assert report.read_text(encoding="utf-8") == "Existing output"
