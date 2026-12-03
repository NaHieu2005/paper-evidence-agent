from paper_evidence.corpus import BM25, ingest


def test_section_metadata_and_table_stay_together(tmp_path):
    document = tmp_path / "measurement.md"
    document.write_text(
        "---\ntitle: Local example\nurl: https://example.test/paper\ndoi: 10.1234/example\n---\n"
        "# Local example\n\n## Result\n\nTable 1. Round latency\n\n"
        "| Method | Seconds |\n|---|---:|\n| FastSum | 18 |\n\n"
        "```text\n# Code text stays in the section\n```\n\n## Setup\n\nA local network.\n",
        encoding="utf-8",
    )
    (tmp_path / "notes.txt").write_text("# This is plain text.\nAppendix.", encoding="utf-8")
    corpus = ingest(tmp_path)
    assert corpus.kind == "local"
    result, setup, notes = corpus.chunks
    assert result.chunk_id == "measurement.result.1"
    assert result.title == "Local example"
    assert result.section == "Result" and result.page is None
    assert result.url == "https://example.test/paper" and result.doi == "10.1234/example"
    assert "Table 1." in result.text and "| FastSum | 18 |" in result.text
    assert "# Code text stays in the section" in result.text
    assert setup.section == "Setup"
    assert "# This is plain text." in notes.text
    retriever = BM25(corpus)
    assert retriever.search("fastsum latency", top_k=1)[0].chunk_id == result.chunk_id
    assert retriever.search("unmentioned vocabulary", top_k=1) == []
