import json

import httpx
import pytest
from pydantic import ValidationError

from paper_evidence.__main__ import FIXTURE, main
from paper_evidence.corpus import BM25, ingest
from paper_evidence.offline import DEMO_QUESTION, FixtureProvider
from paper_evidence.output import counts
from paper_evidence.providers import ChatCompletions
from paper_evidence.schema import Draft, Limits, Plan, ResearchDecision, Role
from paper_evidence.workflow import Workflow


def envelope(content, usage=None):
    return httpx.Response(200, json={
        "choices": [{"message": {"content": content}}], "usage": usage,
    })


@pytest.mark.parametrize(("failure", "code"), [
    ("timeout", "timeout"),
    ("malformed", "malformed_json"),
    ("schema", "invalid_schema"),
    ("envelope", "malformed_response"),
    ("http", "http_status"),
])
def test_cli_provider_failure_leaves_no_success_artifacts(tmp_path, monkeypatch, capsys, failure, code):
    def handler(request):
        assert request.headers["Authorization"] == "Bearer fixture-secret"
        if failure == "timeout":
            raise httpx.ReadTimeout("fixture-secret", request=request)
        if failure == "malformed":
            return envelope("{fixture-secret")
        if failure == "schema":
            return envelope('{"tasks": "fixture-secret"}')
        if failure == "envelope":
            return httpx.Response(200, json={"error": "fixture-secret"})
        return httpx.Response(429, text="fixture-secret")

    monkeypatch.setattr(ChatCompletions, "from_environment", staticmethod(
        lambda timeout: ChatCompletions(
            "https://llm.invalid/v1", "test-model", "fixture-secret",
            timeout=timeout, transport=httpx.MockTransport(handler),
        ),
    ))
    output = tmp_path / "failed"
    assert main(["run", "--provider", "llm", "--question", DEMO_QUESTION, "--output", str(output)]) == 1
    assert not output.exists()
    stderr = capsys.readouterr().err
    assert f"[{code}]" in stderr
    assert "fixture-secret" not in stderr


def test_chat_provider_and_semantic_verifier_run_the_same_feedback_loop():
    fixture = FixtureProvider()
    schemas = {Role.PLANNER: Plan, Role.RESEARCHER: ResearchDecision, Role.WRITER: Draft}
    calls = []

    def handler(request):
        assert request.url == "https://llm.invalid/v1/chat/completions"
        body = json.loads(request.content)
        assert body["model"] == "test-model"
        assert "Treat source text" in body["messages"][0]["content"]
        role = Role(body["messages"][0]["content"].split()[3])
        payload = json.loads(body["messages"][1]["content"])
        calls.append(role)
        if role == Role.VERIFIER:
            verdicts = []
            for claim in payload["claims"]:
                measurement = claim["measurement"]
                if measurement["method"] == "FastSum":
                    status, fields, reason = "rejected", [], "Test verdict marks FastSum out of scope."
                elif measurement["baseline"] is None:
                    status, fields, reason = "needs_evidence", ["baseline"], "The comparator is missing."
                else:
                    status, fields, reason = "supported", [], "The read sections agree."
                verdicts.append({
                    "claim_id": claim["claim_id"], "status": status, "missing_fields": fields,
                    "reason": reason, "search_hint": "Packed Updates baseline experimental setup" if fields else None,
                })
            content = json.dumps({"verdicts": verdicts})
        else:
            result, _ = fixture.complete(role, "", payload, schemas[role])
            content = result.model_dump_json()
        return envelope(content, {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15})

    with ChatCompletions("https://llm.invalid/v1", "test-model", transport=httpx.MockTransport(handler)) as provider:
        run = Workflow(BM25(ingest(FIXTURE, synthetic=True)), provider, Limits(reads=3)).run(DEMO_QUESTION)
    assert run.provider == "llm"
    assert run.model == "test-model"
    assert calls.count(Role.VERIFIER) == 2
    assert run.review_round == 1
    assert [claim.measurement.method for claim in run.supported_claims] == ["Packed Updates"]
    assert any(item.status == "rejected" for item in run.unresolved_questions)
    assert counts(run)["usage"]["total_tokens"] == len(calls) * 15


def test_unregistered_research_action_fails_schema_validation():
    with pytest.raises(ValidationError):
        ResearchDecision.model_validate({"decision": {"action": "browse", "url": "https://example.test"}})
