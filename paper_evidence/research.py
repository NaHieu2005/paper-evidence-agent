"""Propose, test and verify a research decision against the NanoBEIR snapshot."""

from decimal import Decimal
from statistics import mean
from typing import Literal

from pydantic import Field

from .output import json_text
from .providers import Provider
from .schema import Id, Role, Schema
from .study import QUESTIONS, collect, study_inputs
from .study_data import Score, StudySnapshot
from .study_report import evaluate, render_evidence, study_resources


class DecisionPolicy(Schema):
    minimum_gap: Decimal = Field(default=Decimal("0.005"), gt=0, le=1, allow_inf_nan=False)
    minimum_stability: Decimal = Field(default=Decimal("0.8"), gt=0, le=1, allow_inf_nan=False)


class Proposal(Schema):
    decision: Literal["prioritize_one", "shortlist"]
    candidate_ids: list[Id] = Field(min_length=1)
    experiment: Literal["validate_priority", "paired_comparison"]


class Candidate(Schema):
    candidate_id: Id
    model: str
    revision: str
    mean: Decimal
    gap_from_leader: Decimal


PROPOSAL_INSTRUCTIONS = (
    "Choose a research recommendation from these verified screening results. "
    "Return exactly the fields decision, candidate_ids and experiment. "
    "If gap_check_passed and stability_check_passed are both true, return prioritize_one, "
    "the leader_id as the only item in candidate_ids, and validate_priority. "
    "If either check is false, return shortlist, copy all IDs from shortlist_ids exactly, "
    "and return paired_comparison. "
    "If verifier_feedback is present, correct the previous proposal."
)


def evaluation_inputs(result: dict, scores: list[Score], tasks: tuple[str, ...]) -> tuple:
    """Recompute the leave-one-task-out leaders independently from raw score rows."""
    rows = {}
    for score in scores:
        rows.setdefault(score.model_key, {})[score.task] = score.value
    averages = {key: mean(table.values()) for key, table in rows.items()}
    order = sorted(rows, key=lambda key: (-averages[key], key))
    if order != [entry["model"] for entry in result["rankings"]]:
        raise ValueError("candidate ranking failed independent verification")
    if len(order) < 2:
        raise ValueError("a research decision needs at least two comparable model revisions")

    points = {key: sum(rows[key].values(), Decimal(0)) for key in order}
    held_out = {
        task: min(order, key=lambda key: (-(points[key] - rows[key][task]), key))
        for task in tasks
    }
    if held_out != result["leave_one_task_out"]:
        raise ValueError("stability check failed independent verification")
    leader = order[0]
    top_score = averages[leader]
    candidates = [
        Candidate(candidate_id=f"M{i:02d}", model=key[0], revision=key[1],
                  mean=averages[key], gap_from_leader=top_score - averages[key])
        for i, key in enumerate(order, 1)
    ]
    return candidates, sum(key == leader for key in held_out.values()), held_out


def shortlist_ids(candidates: list[Candidate], policy: DecisionPolicy) -> list[str]:
    shortlisted = [candidate.candidate_id for candidate in candidates if candidate.gap_from_leader <= policy.minimum_gap]
    return shortlisted if len(shortlisted) > 1 else [candidate.candidate_id for candidate in candidates[:2]]


def policy_proposal(screening: dict) -> Proposal:
    if screening["gap_check_passed"] and screening["stability_check_passed"]:
        return Proposal(
            decision="prioritize_one", candidate_ids=[screening["leader_id"]], experiment="validate_priority",
        )
    return Proposal(
        decision="shortlist", candidate_ids=screening["shortlist_ids"], experiment="paired_comparison",
    )


def verify_proposal(proposal: Proposal, reference: Proposal) -> dict:
    proposed, expected = set(proposal.candidate_ids), set(reference.candidate_ids)
    reasons = []
    if proposal.decision != reference.decision:
        reasons.append("decision_does_not_match_policy")
    if proposed != expected or len(proposed) != len(proposal.candidate_ids):
        reasons.append("candidate_list_does_not_match_policy")
    if proposal.experiment != reference.experiment:
        reasons.append("experiment_does_not_match_decision")
    return {
        "status": "rejected" if reasons else "verified",
        "reason_codes": reasons, "missing_candidate_ids": sorted(expected - proposed),
        "unexpected_candidate_ids": sorted(proposed - expected),
    }


def research(
    snapshot: StudySnapshot, cohort: str, policy: DecisionPolicy, *, provider: Provider | None = None,
) -> dict[str, str]:
    retriever, expected, groups, _ = study_inputs(snapshot)
    if cohort not in groups:
        raise ValueError(f"unknown dataset-revision cohort: {cohort}")
    question = QUESTIONS[0]
    study = collect(retriever, expected, groups, question, mode="agent", read_budget=len(question.tasks))
    gold = {key: row for task in question.tasks for key, row in expected[task].items()}
    if not evaluate(study, gold, groups, question.tasks)["answer_correct"]:
        raise ValueError("evidence validation failed for the research question")

    result = study.rankings[cohort]
    eligible = set(groups[cohort]["models"])
    evidence = [score for score in study.evidence if score.model_key in eligible]
    candidates, stable, held_out = evaluation_inputs(result, evidence, question.tasks)
    total = len(question.tasks)
    fraction = Decimal(stable) / total
    screening = {
        "leader_id": candidates[0].candidate_id,
        "shortlist_ids": shortlist_ids(candidates, policy),
        "gap_check_passed": candidates[1].gap_from_leader > policy.minimum_gap,
        "stability_check_passed": fraction >= policy.minimum_stability,
    }
    reference = policy_proposal(screening)
    events = [
        {"role": "planner", "action": "fix_decision_criteria", **policy.model_dump(mode="json")},
        {"role": "researcher", "action": "gather_verified_scores", "rows": len(evidence), "cohort": cohort},
        {"role": "writer", "action": "propose_macro_leader", "candidate_id": candidates[0].candidate_id,
         "status": "provisional"},
        {"role": "evaluator", "action": "check_margin_and_stability",
         "leader_gap": str(candidates[1].gap_from_leader), "leave_one_out_wins": stable,
         "leave_one_out_total": total, "head_to_head": dict(result["head_to_head"]), **screening},
        {"role": "verifier", "action": "replay_score_and_stability_checks", "status": "verified"},
    ]

    feedback = None
    model_calls = 0
    for attempt in range(1, 3):
        tokens = None
        if provider is None:
            proposal = reference
        else:
            proposal, tokens = provider.complete(Role.WRITER, PROPOSAL_INSTRUCTIONS, {
                **screening, "verifier_feedback": feedback,
            }, Proposal)
            model_calls += 1
        events.append({
            "role": "writer", "action": "propose_experiment", "attempt": attempt,
            "proposal": proposal.model_dump(), "token_usage": tokens.model_dump() if tokens else None,
        })
        feedback = verify_proposal(proposal, reference)
        events.append({"role": "verifier", "action": "verify_recommendation", "attempt": attempt, **feedback})
        if feedback["status"] == "verified":
            break

    accepted = proposal if feedback["status"] == "verified" else None
    engine = f"{provider.model or provider.name} via the configured endpoint" if provider else "deterministic policy"
    decision = {
        "cohort": cohort, "model": provider.model if provider else None, "proposal_engine": engine,
        "model_calls": model_calls, "upstream_commit": snapshot.commit,
        "policy": policy.model_dump(mode="json"), "provisional_candidate": candidates[0].model_dump(mode="json"),
        "eligibility": {"model_revisions": len(candidates), "score_rows": len(evidence), "tasks": total},
        "evaluation": {
            "runner_up": candidates[1].model_dump(mode="json"),
            "mean_gap": str(candidates[1].gap_from_leader), "stability_fraction": str(fraction),
            "leave_one_out_leaders": held_out, "head_to_head": dict(result["head_to_head"]), **screening,
        },
        "verified_proposal": accepted.model_dump() if accepted else None,
        "verification": feedback,
    }
    return {
        "proposal.md": render_proposal(cohort, policy, candidates, stable, total, result, accepted, engine),
        "decision.json": json_text(decision),
        "evidence.csv": render_evidence(snapshot, {cohort: groups[cohort]}, evidence),
        "trace.json": json_text({
            "upstream_commit": snapshot.commit,
            "collection": {
                "resources": study_resources(study),
                "events": [event.model_dump(mode="json", exclude_none=True) for event in study.state.events],
            },
            "model_calls": model_calls, "events": events,
        }),
    }


def render_proposal(cohort, policy, candidates, stable, total, result, accepted, engine) -> str:
    leader, runner_up = candidates[:2]
    status = {
        "prioritize_one": "Prioritize one model for a held-out validation",
        "shortlist": "Shortlist candidates for a paired comparison",
    }
    lines = [
        "# NanoBEIR research proposal", "",
        f"**Question** — Does cohort {cohort}'s macro leader warrant a single-model recommendation?",
        "",
        f"**Decision policy** — Prioritize one model when the macro advantage exceeds "
        f"{policy.minimum_gap} nDCG@10 and the lead holds in at least {policy.minimum_stability:.0%} "
        "of leave-one-task-out checks. These thresholds define the demo's screening policy.", "",
        "## Provisional proposal and assessment", "",
        f"The macro-average nominates **{leader.model}** ({leader.mean:.5f}) ahead of "
        f"**{runner_up.model}** ({runner_up.mean:.5f}). The advantage is **{runner_up.gap_from_leader:.5f}** "
        f"and the original leader stays first in **{stable}/{total}** leave-one-task-out checks.", "",
        f"Against the runner-up, it wins **{result['head_to_head'].get('win', 0)}**, "
        f"ties **{result['head_to_head'].get('tie', 0)}**, and loses **{result['head_to_head'].get('loss', 0)}** "
        f"of the {total} pairwise task comparisons.", "",
        "## Verified recommendation", "",
    ]
    if accepted is None:
        lines += ["The proposal failed verification. The evidence supports the assessment above.", ""]
    else:
        lines += [f"**{status[accepted.decision]}**.", ""]
        selected = set(accepted.candidate_ids)
        for candidate in candidates:
            if candidate.candidate_id in selected:
                lines.append(f"- **{candidate.model}** — macro nDCG@10 {candidate.mean:.5f}.")
        lines += [
            "", "## Next experiment", "",
            "Test whether the provisional leader's advantage persists on a held-out retrieval workload. "
            "Freeze one corpus, set of labeled queries and relevance judgments. Run the proposed candidates and "
            "the current runner-up on the same inputs and collect per-query nDCG@10. "
            "Use the runner-up as the primary comparator.", "",
            "Use paired bootstrap intervals over queries for the primary gap. Require the lower 95% confidence "
            f"bound to exceed {policy.minimum_gap} before concluding a practically meaningful advantage. "
            "The held-out experiment is proposed work.", "",
        ]

    lines += [
        f"Proposal engine: {engine}. Python checks the arithmetic and the proposal against the fixed policy.", "",
        "[Verified source rows](evidence.csv) · [Decision and policy](decision.json) · [Run trace](trace.json)",
    ]
    return "\n".join(lines) + "\n"
