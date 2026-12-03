"""Bounded Planner → Researcher → Writer → Verifier state machine."""

from time import perf_counter

from .corpus import Retriever
from .evidence import ResearchTools, check_claim
from .providers import Provider, ProviderError
from .schema import (
    BatchAnswer, Draft, Feedback, FinishResearch, Limits, Plan, ReadSection,
    RecordEvidence, ResearchDecision, Role, RunState, SearchSections, SemanticReview,
)

PLAN = (
    "Decompose the question into one to six answerable empirical subquestions. "
    "List the fields needed to establish each answer. Require baseline and direction "
    "for relative changes and conditions when the question asks for them."
)
EXTRACT = (
    "Each evidence record uses a single continuous quote from one read section. "
    "Every non-null measurement field must appear literally in that quote. Use null for an absent field. "
    "Use experiment only for an explicit shared study, run, or table identifier. "
    "Use separate records for different measurements. Never invent a comparison baseline."
)
WRITE = (
    "Write structured findings using the supplied tasks and evidence. For each non-null field, "
    "give the evidence IDs establishing its exact value in citations, with field names as keys. "
    "Copy values verbatim from those records. A quantitative finding needs method, metric, value, "
    "unit and scope. Use null for unknown fields and omit their citation keys. "
    "Include partially supported findings so the verifier can request missing conditions. "
    "Keep claim IDs stable when revising the same finding. "
    "Only join sections within the same document that explicitly identify the same method and experiment. "
    "Only include results relevant to the subquestions. Return no claims when the question has no evidence."
)
RESEARCH = (
    "Choose exactly one registered action. Search using local lexical terms, read one candidate ID, "
    "record an evidence quotation from a read section, or finish when finished or unable to progress. "
    "Use the question or plan for initial queries. For feedback, target the named method, missing field "
    "and experimental setup, and choose a new query or an unread candidate. Respect the remaining limits. "
    "Read only relevant sections and do not repeat queries or reads. " + EXTRACT
)
BASELINE = (
    "Answer in one pass using only the provided retrieved sections. "
    "Return the plan, evidence records and draft in the same object. "
    "Evidence IDs for draft references are E1, E2, and so on in record list order. "
    "Keep records within the provided record limit. " + PLAN + " " + EXTRACT + " " + WRITE
)
VERIFY = (
    "Review every claim supplied here for relevance and whether the cited text actually entails each field. "
    "Check experimental identity for cross-section joins, measurement scope and the reported comparison. "
    "Return exactly one verdict per claim ID. Use supported when all required evidence is present, "
    "needs_evidence for a gap that can be searched, and rejected for wrong or unrelated claims. "
    "For needs_evidence, provide at least one missing measurement field and a focused search hint. "
    "Keep reasons short and grounded in the evidence."
)


def dumps(items):
    return [item.model_dump(mode="json") for item in items]


class Workflow:
    def __init__(self, retriever: Retriever, provider: Provider, limits: Limits):
        self.retriever = retriever
        self.provider = provider
        self.limits = limits

    def _call(self, state, role, instructions, payload, schema):
        state.model_call_count += 1
        try:
            result, usage = self.provider.complete(role, instructions, payload, schema)
        except ProviderError as exc:
            state.log(role, "provider_call", status="error", reason_code=exc.code)
            raise
        state.token_usage.append(usage)
        state.log(role, "provider_call")
        return result

    def _research(self, state: RunState, reserved_calls: int):
        role = Role.RESEARCHER
        state.log(role, "enter")
        tools = ResearchTools(state, self.retriever, role)
        entered_at = len(state.events)
        stalled_actions = 0
        action_map = {
            "search_sections": tools.search_sections,
            "read_section": tools.read_section,
            "record_evidence": tools.record_evidence,
        }
        while state.model_call_count + reserved_calls < state.limits.model_calls:
            remaining = {
                action: getattr(state.limits, limit) - state.tool_count[action]
                for action, limit in (
                    ("search_sections", "searches"), ("read_section", "reads"),
                    ("record_evidence", "records"),
                )
            }
            result = self._call(state, role, RESEARCH, {
                "question": state.question,
                "plan": state.plan.model_dump(),
                "review_round": state.review_round,
                "feedback": dumps(item for item in state.unresolved_questions if item.status == "needs_evidence"),
                "remaining": remaining,
                "queries_run": state.queries_run,
                "candidates": dumps(state.candidate_chunks.values()),
                "read_sections": dumps(state.chunks_read.values()),
                "evidence": dumps(state.evidence_records.values()),
                "actions_this_round": [
                    event.model_dump(exclude_none=True)
                    for event in state.events[entered_at:] if event.action in action_map
                ],
            }, ResearchDecision)
            decision = result.decision
            if isinstance(decision, FinishResearch):
                state.log(role, "finish", reason_code="research_finished")
                return
            progressed = action_map[decision.action](decision)
            stalled_actions = 0 if progressed else stalled_actions + 1
            if stalled_actions >= 2:
                state.log(role, "finish", reason_code="stalled_actions")
                return
        state.log(role, "finish", reason_code="reserved_model_calls")

    def _verify(self, state: RunState, *, semantic: bool):
        role = Role.VERIFIER
        state.log(role, "enter")
        previous_feedback = state.unresolved_questions
        findings = {claim.claim_id: check_claim(claim, state) for claim in state.draft_claims}
        eligible = [
            claim for claim in state.draft_claims
            if findings[claim.claim_id] is None or findings[claim.claim_id].status == "needs_evidence"
        ]
        if semantic and eligible:
            cited_ids = {item for claim in eligible for group in claim.citations.values() for item in group}
            records = [record for key, record in state.evidence_records.items() if key in cited_ids]
            source_ids = sorted({record.source.chunk_id for record in records})
            review = self._call(state, role, VERIFY, {
                "question": state.question, "plan": state.plan.model_dump(),
                "claims": dumps(eligible), "evidence": dumps(records),
                "read_sections": dumps(state.chunks_read[key] for key in source_ids),
            }, SemanticReview)
            if (
                len(review.verdicts) != len(eligible)
                or {v.claim_id for v in review.verdicts} != {claim.claim_id for claim in eligible}
                or any(v.status == "needs_evidence" and not v.missing_fields for v in review.verdicts)
            ):
                state.log(role, "semantic_review", status="error", reason_code="invalid_verdicts")
                raise ProviderError("invalid_verdicts", "verifier: invalid verdict coverage or missing fields.")
            verdicts = {verdict.claim_id: verdict for verdict in review.verdicts}
            for claim in eligible:
                verdict = verdicts[claim.claim_id]
                state.log(role, "semantic_review", reason_code=verdict.status)
                previous = findings[claim.claim_id]
                if verdict.status == "supported":
                    continue
                ids = list(dict.fromkeys(item for group in claim.citations.values() for item in group))
                previous_fields = previous.missing_fields if previous else []
                findings[claim.claim_id] = Feedback(
                    task_id=claim.task_id, claim_id=claim.claim_id, status=verdict.status,
                    code="semantic_review",
                    missing_fields=list(dict.fromkeys([*previous_fields, *verdict.missing_fields])),
                    reason=verdict.reason,
                    evidence_ids=ids,
                    source_ids=sorted({state.evidence_records[key].source.chunk_id for key in ids}),
                    search_hint=verdict.search_hint or (previous.search_hint if previous else None),
                )

        state.supported_claims = []
        state.unresolved_questions = []
        tasks_with_findings = set()
        for claim in state.draft_claims:
            tasks_with_findings.add(claim.task_id)
            feedback = findings[claim.claim_id]
            if feedback is None:
                state.supported_claims.append(claim)
                ids = list(dict.fromkeys(item for group in claim.citations.values() for item in group))
                state.log(role, "check_claim", reason_code="supported", evidence_ids=ids)
            else:
                state.unresolved_questions.append(feedback)
                state.log(
                    role, "check_claim", status="denied", reason_code=feedback.code,
                    missing_fields=feedback.missing_fields, source_ids=feedback.source_ids,
                    evidence_ids=feedback.evidence_ids,
                )

        retained = [
            item for item in previous_feedback
            if item.claim_id is not None and item.claim_id not in findings
        ]
        state.unresolved_questions.extend(retained)
        tasks_with_findings.update(item.task_id for item in retained)
        for task in state.plan.tasks:
            if task.task_id not in tasks_with_findings:
                feedback = Feedback(
                    task_id=task.task_id, status="needs_evidence", code="no_finding",
                    missing_fields=task.required_fields,
                    reason=f"No relevant finding was established for: {task.question}",
                    search_hint=task.question,
                )
                state.unresolved_questions.append(feedback)
                state.log(role, "check_task", status="denied", reason_code=feedback.code,
                          missing_fields=feedback.missing_fields)
        state.verifier_feedback.extend(state.unresolved_questions)

    def _agent(self, state: RunState) -> str:
        state.log(Role.PLANNER, "enter")
        state.plan = self._call(
            state, Role.PLANNER, PLAN + " Return only the research plan.", {"question": state.question}, Plan,
        )
        semantic = self.provider.semantic_review
        reserved = 1 + int(semantic)
        previous_evidence = 0
        while True:
            self._research(state, reserved)
            state.log(Role.WRITER, "enter")
            draft = self._call(state, Role.WRITER, WRITE, {
                "question": state.question, "plan": state.plan.model_dump(),
                "evidence": dumps(state.evidence_records.values()),
                "feedback": dumps(state.unresolved_questions),
                "previous_draft": dumps(state.draft_claims),
            }, Draft)
            state.draft_claims = draft.claims
            self._verify(state, semantic=semantic)
            if not state.unresolved_questions:
                return "resolved"
            if not any(item.status == "needs_evidence" for item in state.unresolved_questions):
                return "rejected_findings"
            if state.mode == "no-feedback":
                return "feedback_disabled"
            if state.review_round and len(state.evidence_records) == previous_evidence:
                return "no_new_evidence"
            if state.review_round >= state.limits.reviews:
                return "review_budget"
            if state.model_call_count + reserved >= state.limits.model_calls:
                return "model_budget"
            if state.tool_count["record_evidence"] >= state.limits.records:
                return "record_budget"
            previous_evidence = len(state.evidence_records)
            state.review_round += 1
            state.log(
                Role.WORKFLOW, "route_to_researcher", reason_code="evidence_requested",
                missing_fields=list(dict.fromkeys(
                    field for item in state.unresolved_questions if item.status == "needs_evidence"
                    for field in item.missing_fields
                )),
            )

    def _baseline(self, state: RunState) -> str:
        role = Role.BASELINE
        state.log(role, "enter")
        tools = ResearchTools(state, self.retriever, role)
        tools.search_sections(SearchSections(
            action="search_sections", query=state.question, top_k=state.limits.reads,
        ))
        for chunk_id in state.candidate_chunks:
            tools.read_section(ReadSection(action="read_section", chunk_id=chunk_id))
        answer = self._call(state, role, BASELINE, {
            "question": state.question, "read_sections": dumps(state.chunks_read.values()),
            "record_limit": state.limits.records,
        }, BatchAnswer)
        state.plan = answer.plan
        for record in answer.records:
            if state.tool_count["record_evidence"] >= state.limits.records:
                break
            tools.record_evidence(record)
        state.draft_claims = answer.draft.claims
        self._verify(state, semantic=False)
        return "one_pass_complete"

    def run(self, question: str, mode: str = "agent") -> RunState:
        state = RunState(
            question=question, mode=mode, provider=self.provider.name,
            model=self.provider.model, limits=self.limits,
        )
        started = perf_counter()
        state.stop_reason = self._baseline(state) if mode == "rag" else self._agent(state)
        state.elapsed_ms = round((perf_counter() - started) * 1000, 3)
        state.log(Role.WORKFLOW, "stop", reason_code=state.stop_reason)
        return state
