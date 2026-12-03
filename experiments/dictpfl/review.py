"""Research, evaluate and verify three DictPFL questions against a local pilot."""

import argparse
from contextlib import nullcontext
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from typing import Literal

from pydantic import Field

from paper_evidence.corpus import BM25
from paper_evidence.evidence import ResearchTools
from paper_evidence.output import json_text, publish
from paper_evidence.providers import ChatCompletions, ProviderError
from paper_evidence.schema import (
    Chunk, Corpus, Id, Limits, ReadSection, Role, RunState, Schema, SearchSections,
)


PAPER = "https://papers.nips.cc/paper_files/paper/2025/file/adb02256990eb4369268d554fbfc287f-Paper-Conference.pdf"
UPSTREAM = "https://github.com/loopleap-lab/DictPFL/blob/67d7f548f6217d7fee6d71f57cdc2bf805239e4c"
POSEIDON = "https://www.ndss-symposium.org/ndss-paper/poseidon-privacy-preserving-federated-neural-network-learning/"


class Recommendation(Schema):
    next_action: Literal["test_prme", "profile_openfhe", "evaluate_threshold", "deploy"]
    citations: list[Id] = Field(min_length=1)


@dataclass(frozen=True)
class Question:
    case_id: str
    question: str
    required: tuple[str, ...]
    next_action: str
    experiment: str


QUESTIONS = (
    Question(
        "slot-boundary",
        "Can pruning lookup-table gradients to a CKKS slot boundary reduce bytes while preserving utility?",
        ("dictpfl.prme", "dictpfl.cost", "pilot.slots"), "test_prme",
        "Compare unmodified PrME with a shared ciphertext-budget rule on the same ViT and client splits. "
        "Keep TIP, HRC and encryption parameters fixed. Report cumulative serialized bytes to a "
        "prespecified accuracy target, final accuracy, and per-round ciphertext counts.",
    ),
    Question(
        "modulus-chain",
        "Can an addition-only CKKS aggregation use a shorter modulus chain, and does that beat upstream?",
        ("dictpfl.depth", "pilot.chain"), "profile_openfhe",
        "Benchmark the official OpenFHE depth-one path first. Compare an addition-only profile under the "
        "same ring dimension and validated security policy. Measure ciphertext bytes, numerical error, "
        "and wall-clock time. Profile ciphertext-plaintext multiplication separately if weighting needs it.",
    ),
    Question(
        "decryption-authority",
        "Can DictPFL use collective decryption if the single-authority trust assumption is unacceptable?",
        ("dictpfl.trust", "poseidon.collective"), "evaluate_threshold",
        "Specify the corruption and dropout assumptions, then prototype decryption of aggregates with "
        "OpenFHE's supported multiparty primitives. Measure setup and decryption cost, minimum cooperating "
        "clients and accuracy parity. Review leakage from released aggregates separately.",
    ),
)

PROMPT = (
    "Return only next_action and citations. "
    "The evaluator determines the evidence scope. Copy all required_source_ids into citations. "
    "For a question about pruning to a ciphertext slot boundary, select test_prme. "
    "For a question about CKKS modulus chains or the upstream depth, select profile_openfhe. "
    "For a question about collective or threshold decryption and trust, select evaluate_threshold. "
    "On a retry, copy the corrected values in verifier_feedback."
)


def measured_effect(pilot: dict, configuration: str) -> dict:
    baseline = {row["seed"]: row for row in pilot["trials"] if row["configuration"] == "baseline"}
    trial = {row["seed"]: row for row in pilot["trials"] if row["configuration"] == configuration}
    if set(baseline) != set(trial) or set(trial) != set(pilot["setup"]["seeds"]):
        raise ValueError(f"incomplete paired pilot measurements for {configuration}")
    if any(row["max_average_error"] > pilot["setup"]["max_average_error"]
           for row in [*baseline.values(), *trial.values()]):
        raise ValueError("pilot contains an out-of-tolerance encrypted average")
    changes = [100 * (trial[seed]["held_out_mse"] / baseline[seed]["held_out_mse"] - 1) for seed in trial]
    savings = [
        100 * (1 - trial[seed]["median_uplink_bytes"] / baseline[seed]["median_uplink_bytes"])
        for seed in trial
    ]
    return {
        "median_uplink_reduction_percent": median(savings),
        "worst_mse_increase_percent": max(changes),
        "passes": min(savings) > 0 and max(changes) <= pilot["setup"]["mse_limit_percent"],
    }


def source_index(pilot: dict, slot: dict, chain: dict) -> BM25:
    notes = {
        "dictpfl.prme": (
            "DictPFL PrME pruning, slot alignment, TIP and HRC", f"{PAPER}#page=6",
            "DictPFL keeps a common mask across clients so the same CKKS positions aggregate together. "
            "Its temporal pruning and reactivation use earlier global gradients and must remain "
            "comparable in a follow-up experiment.",
        ),
        "dictpfl.cost": (
            "DictPFL ciphertext counting and upload bytes", f"{UPSTREAM}/openfhe/main.cpp#L29-L53",
            "The official OpenFHE benchmark already uses ceiling division of parameter count by "
            "available slots to count ciphertexts.",
        ),
        "dictpfl.depth": (
            "DictPFL OpenFHE depth-one benchmark and multiplication", f"{UPSTREAM}/openfhe/main.cpp#L160-L217",
            "The official code already defaults to multiplicative depth one and benchmarks addition "
            "and ciphertext-plaintext multiplication separately.",
        ),
        "dictpfl.trust": (
            "DictPFL key authority and threat model", f"{PAPER}#page=4",
            "The paper assumes a trusted key authority and a semi-honest server. It provides a "
            "protocol for sending encrypted local gradients and releasing the aggregate to clients.",
        ),
        "poseidon.collective": (
            "POSEIDON multiparty HE and collective keys", POSEIDON,
            "POSEIDON is an example of federated training with multiparty HE under stated passive-"
            "adversary assumptions. Its published performance is from a different protocol.",
        ),
        "pilot.slots": (
            "Local CKKS pilot slot boundary and MSE", None,
            f"Serialized uplink decreases by median {slot['median_uplink_reduction_percent']:.2f}% "
            f"and worst held-out MSE increases by {slot['worst_mse_increase_percent']:.2f}% across "
            f"the synthetic seed pairs. The MSE screen is {pilot['setup']['mse_limit_percent']}%.",
        ),
        "pilot.chain": (
            "Local CKKS pilot shortened chain and numerical error", None,
            f"At fixed retained coordinates the shorter TenSEAL chain reduces median uplink by "
            f"{chain['median_uplink_reduction_percent']:.2f}% within the synthetic pilot. "
            "This comparison uses two constructed TenSEAL configurations with addition-only aggregation.",
        ),
    }
    return BM25(Corpus(kind="local", chunks=[
        Chunk(document_id=key.split(".")[0], chunk_id=key, title=title, section=title, url=url, text=text)
        for key, (title, url, text) in notes.items()
    ]))


def review(pilot: dict, provider: ChatCompletions | None = None) -> dict[str, str]:
    slot = measured_effect(pilot, "slot_aligned")
    chain = measured_effect(pilot, "short_chain")
    index = source_index(pilot, slot, chain)
    modes = {
        "slot-boundary": "pilot_support" if slot["passes"] else "pilot_tradeoff",
        "modulus-chain": "pilot_only" if chain["passes"] else "pilot_tradeoff",
        "decryption-authority": "unmeasured",
    }
    traces = []
    lines = [
        "# DictPFL research review", "",
        "The experiment uses real CKKS operations in a synthetic frozen-dictionary training workload. "
        "The research questions distinguish the published DictPFL method, local measurements, and "
        "validation work that has yet to run.", "",
    ]
    if len(pilot["trials"]) != len(pilot["settings"]) * len(pilot["setup"]["seeds"]):
        raise ValueError("unexpected number of pilot trials")

    for q in QUESTIONS:
        state = RunState(question=q.question, mode="agent", provider=provider.name if provider else "paper-review-policy",
                         limits=Limits(reads=7, searches=8))
        tools = ResearchTools(state, index, Role.RESEARCHER)
        tools.search_sections(SearchSections(action="search_sections", query=q.question, top_k=3))
        for key in q.required:
            if key not in state.candidate_chunks:
                state.log(Role.VERIFIER, "request_source", reason_code="missing_source", source_ids=[key])
                tools.search_sections(SearchSections(action="search_sections", query=index.read(key).title, top_k=3))
            if not tools.read_section(ReadSection(action="read_section", chunk_id=key)):
                raise ValueError(f"could not read required source {key}")
        verdict = modes[q.case_id]
        state.log(Role.VERIFIER, "verify_pilot_scope", reason_code=verdict, source_ids=list(q.required))
        reference = Recommendation(next_action=q.next_action, citations=list(q.required))
        feedback = None
        proposals = []
        for _ in range(2):
            if provider:
                state.model_call_count += 1
                proposal, usage = provider.complete(Role.WRITER, PROMPT, {
                    "question": q.question, "evaluated_verdict": verdict,
                    "required_source_ids": q.required, "verifier_feedback": feedback,
                    "sources": {key: state.chunks_read[key].text for key in q.required},
                }, Recommendation)
                state.token_usage.append(usage)
            else:
                proposal = reference
            differences = ["next_action"] if proposal.next_action != reference.next_action else []
            if sorted(proposal.citations) != sorted(reference.citations):
                differences.append("citations")
            valid = not differences
            proposals.append({"proposal": proposal.model_dump(), "invalid_fields": differences})
            state.log(Role.WRITER, "propose", reason_code=proposal.next_action, source_ids=proposal.citations)
            state.log(Role.VERIFIER, "check_recommendation", status="ok" if valid else "denied",
                      reason_code="verified" if valid else "unsupported_recommendation")
            if valid:
                break
            feedback = {field: getattr(reference, field) for field in differences}
        state.stop_reason = "verified" if valid else "recommendation_withheld"
        state.log(Role.WORKFLOW, "stop", reason_code=state.stop_reason)
        traces.append({
            "question": q.question, "case_id": q.case_id, "evaluated_verdict": verdict,
            "model_calls": state.model_call_count, "stop_reason": state.stop_reason,
            "proposal": proposal.model_dump() if valid else None, "attempts": proposals,
            "events": [event.model_dump(mode="json", exclude_none=True) for event in state.events],
        })
        lines += [f"## {q.question}", "", f"**Verified evidence scope** — `{verdict}`.", ""]
        for key in q.required:
            source = state.chunks_read[key]
            link = f" [{source.title}]({source.url})" if source.url else ""
            lines.append(f"- {source.text}{link}")
        lines += ["", f"**Next experiment** — {q.experiment}" if valid
                  else "The verifier withheld the proposed next experiment.", ""]

    model = provider.model if provider else None
    lines += [f"Proposal provider: {model or 'deterministic policy'}.", ""]
    return {
        "research.md": "\n".join(lines),
        "trace.json": json_text({"model": model, "questions": traces}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--provider", choices=("offline", "llm"), default="offline")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("use a fresh output directory")
    raw = args.pilot.read_bytes()
    try:
        endpoint = ChatCompletions.from_environment(120) if args.provider == "llm" else nullcontext(None)
        with endpoint as model:
            files = review(json.loads(raw), model)
        trace = json.loads(files["trace.json"])
        trace["pilot_results_sha256"] = sha256(raw).hexdigest()
        files["trace.json"] = json_text(trace)
        publish(args.output, files)
    except (ProviderError, ValueError) as error:
        parser.exit(1, f"Research review failed: {error}\n")
    print(args.output / "research.md")


if __name__ == "__main__":
    main()
