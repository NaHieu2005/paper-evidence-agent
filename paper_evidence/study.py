"""Evidence gathering and exact analysis for the NanoBEIR research demo."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal
from time import perf_counter
from typing import Literal

from pydantic import TypeAdapter

from .corpus import BM25
from .evidence import ResearchTools
from .schema import Chunk, Corpus, Limits, ReadSection, Role, RunState, SearchSections
from .study_data import Score, StudySnapshot, TASKS, UPSTREAM, cohorts


ALL_TASKS = tuple(TASKS)
SCORE_PAGE = TypeAdapter(list[Score])
PAGE_PREFIX = "score."


@dataclass(frozen=True)
class StudyQuestion:
    case_id: str
    question: str
    tasks: tuple[str, ...]
    unsupported: str | None = None


QUESTIONS = (
    StudyQuestion(
        "all-tasks",
        "Which retrieval models lead across all 13 NanoBEIR tasks on nDCG@10, and where does the lead change?",
        ALL_TASKS,
    ),
    StudyQuestion("scientific-claims", "Which model leads on SciFact scientific claims?",
                  ("NanoSciFactRetrieval",)),
    StudyQuestion("scientific-search", "Do the same models lead on SciFact and SCIDOCS?",
                  ("NanoSciFactRetrieval", "NanoSCIDOCSRetrieval")),
    StudyQuestion("health-science", "Compare retrieval on biomedical nutrition and scientific claims.",
                  ("NanoNFCorpusRetrieval", "NanoSciFactRetrieval")),
    StudyQuestion("fact-verification", "Compare FEVER and Climate-FEVER fact verification.",
                  ("NanoFEVERRetrieval", "NanoClimateFeverRetrieval")),
    StudyQuestion("arguments", "Compare ArguAna counterarguments and Touche 2020 argument search.",
                  ("NanoArguAnaRetrieval", "NanoTouche2020Retrieval")),
    StudyQuestion("question-answering", "Compare Natural Questions and HotpotQA retrieval.",
                  ("NanoNQRetrieval", "NanoHotpotQARetrieval")),
    StudyQuestion("finance-entities", "Compare FiQA-2018 financial questions and DBPedia entity search.",
                  ("NanoFiQA2018Retrieval", "NanoDBPediaRetrieval")),
    StudyQuestion("web-questions", "Compare MS MARCO passage search and Quora question duplicates.",
                  ("NanoMSMARCORetrieval", "NanoQuoraRetrieval")),
    StudyQuestion("four-domains", "Compare biomedical, scientific, financial and multi-hop retrieval.",
                  ("NanoNFCorpusRetrieval", "NanoSciFactRetrieval", "NanoFiQA2018Retrieval", "NanoHotpotQARetrieval")),
    StudyQuestion("latency", "Which NanoBEIR model has the lowest p95 inference latency?",
                  (), "The snapshot contains nDCG@10 scores. A p95 latency comparison needs matched latency measurements."),
    StudyQuestion("test-split", "Rank the models on the NanoBEIR test split.",
                  (), "The snapshot uses the upstream train split. No test-split scores are in this snapshot."),
)


def make_index(snapshot: StudySnapshot) -> BM25:
    by_task = defaultdict(list)
    for row in snapshot.scores:
        by_task[row.task].append(row)
    chunks = [
        Chunk(
            document_id="nanobeir", title="NanoBEIR retrieval scores", section=f"{task} {TASKS[task]}",
            chunk_id=f"{PAGE_PREFIX}{task}", url=UPSTREAM,
            text=f"{task} {TASKS[task]} nDCG@10 train default\n"
                 + SCORE_PAGE.dump_json(rows).decode("utf-8"),
        )
        for task, rows in sorted(by_task.items())
    ]
    chunks.append(Chunk(
        document_id="protocol", title="NanoBEIR benchmark protocol", section="All tasks and model eligibility",
        chunk_id="protocol.nanobeir", url=UPSTREAM,
        text=(
            "NanoBEIR uses 13 retrieval tasks. The study ranks models by macro-average nDCG@10 across "
            "all tasks. Complete model results with identical dataset revisions belong to the same ranking. "
            "The data files designate the train split and default subset. Each separate benchmark revision "
            "uses its own ranking. This reference documents scope and the difference between a score and "
            "an inference latency measurement."
        ),
    ))
    return BM25(Corpus(kind="local", chunks=chunks))


@dataclass
class StudyRun:
    state: RunState
    evidence: list[Score]
    missing_tasks: list[str]
    rankings: dict


def verified_pages(state: RunState, requested: set[str], expected: dict) -> dict[str, list[Score]]:
    pages = {}
    for task in sorted(requested):
        key = f"{PAGE_PREFIX}{task}"
        if key not in state.chunks_read:
            continue
        chunk = state.chunks_read[key]
        rows = SCORE_PAGE.validate_json(chunk.text.partition("\n")[2])
        seen = {(row.model_key, row.task): row for row in rows}
        if len(rows) != len(seen) or seen != expected[task]:
            raise ValueError(f"invalid evidence matrix for {task}")
        pages[task] = rows
    return pages


def collect(
    retriever: BM25, expected: dict, groups: dict, question: StudyQuestion, *,
    mode: Literal["agent", "no-feedback", "rag"], read_budget: int,
) -> StudyRun:
    started = perf_counter()
    state = RunState(
        question=question.question, mode=mode, provider="benchmark-audit",
        limits=Limits(reads=read_budget, searches=1 + len(TASKS), reviews=1),
    )
    state.log(Role.PLANNER, "set_scope", source_ids=[f"{PAGE_PREFIX}{task}" for task in question.tasks])
    if question.unsupported:
        state.log(Role.VERIFIER, "verify_scope", status="denied", reason_code="unsupported_protocol")
        state.stop_reason = "unsupported_protocol"
        state.log(Role.WORKFLOW, "stop", reason_code=state.stop_reason)
        state.elapsed_ms = round((perf_counter() - started) * 1000, 3)
        return StudyRun(state, [], [], {})

    requested = set(question.tasks)
    tools = ResearchTools(state, retriever, Role.BASELINE if mode == "rag" else Role.RESEARCHER)
    tools.search_sections(SearchSections(action="search_sections", query=question.question, top_k=read_budget))
    for key in state.candidate_chunks:
        if mode == "rag" or (key.startswith(PAGE_PREFIX) and key[len(PAGE_PREFIX):] in requested):
            tools.read_section(ReadSection(action="read_section", chunk_id=key))

    pages = verified_pages(state, requested, expected)
    missing = sorted(requested - pages.keys())
    state.log(Role.VERIFIER, "verify_dataset_coverage", reason_code="incomplete" if missing else "complete",
              source_ids=[f"{PAGE_PREFIX}{task}" for task in missing])
    if missing and mode == "agent" and state.tool_count["read_section"] < read_budget:
        state.review_round = 1
        state.log(Role.WORKFLOW, "route_to_researcher", reason_code="missing_datasets",
                  source_ids=[f"{PAGE_PREFIX}{task}" for task in missing])
        for task in missing:
            if state.tool_count["read_section"] >= read_budget:
                break
            query = f"{task} {TASKS[task]}"
            tools.search_sections(SearchSections(action="search_sections", query=query, top_k=3))
            tools.read_section(ReadSection(action="read_section", chunk_id=f"{PAGE_PREFIX}{task}"))
        pages = verified_pages(state, requested, expected)
        missing = sorted(requested - pages.keys())
        state.log(Role.VERIFIER, "verify_dataset_coverage", reason_code="incomplete" if missing else "complete",
                  source_ids=[f"{PAGE_PREFIX}{task}" for task in missing])

    evidence = [row for task in question.tasks for row in pages.get(task, [])]
    rankings = {}
    if not missing:
        state.log(Role.WRITER, "calculate_rankings", source_ids=[f"{PAGE_PREFIX}{task}" for task in question.tasks])
        rankings = calculate(evidence, question.tasks, groups)
    state.stop_reason = "incomplete_evidence" if missing else "complete"
    state.log(Role.WORKFLOW, "stop", reason_code=state.stop_reason)
    state.elapsed_ms = round((perf_counter() - started) * 1000, 3)
    return StudyRun(state, evidence, missing, rankings)


def calculate(evidence: list[Score], tasks: tuple[str, ...], groups: dict) -> dict:
    by_model = defaultdict(dict)
    for row in evidence:
        by_model[row.model_key][row.task] = row

    result = {}
    for label, group in groups.items():
        rows = [by_model[key] for key in group["models"]]
        ranked = rank(rows, tasks)
        best, *remaining = ranked
        runner_up = remaining[0] if remaining else None
        task_maxima = {task: max(table[task].value for table in rows) for task in tasks}
        task_winners = {
            task: [table[task] for table in rows if table[task].value == task_maxima[task]]
            for task in tasks
        }
        by_version = defaultdict(list)
        for table in rows:
            versions = {table[task].evaluator for task in tasks}
            if len(versions) == 1:
                by_version[versions.pop()].append(table)
        largest = min(by_version, key=lambda version: (-len(by_version[version]), version), default=None)
        result[label] = {
            "rankings": ranked,
            "task_winners": task_winners,
            "head_to_head": (
                Counter(
                    "win" if by_model[best["model"]][task].value > by_model[runner_up["model"]][task].value
                    else "loss" if by_model[best["model"]][task].value < by_model[runner_up["model"]][task].value
                    else "tie"
                    for task in tasks
                ) if runner_up else {}
            ),
            "leave_one_task_out": {
                drop: rank(rows, tuple(task for task in tasks if task != drop))[0]["model"]
                for drop in tasks
            } if len(tasks) > 1 else {},
            "same_evaluator": {
                "version": largest, "rankings": rank(by_version[largest], tasks),
            } if largest else None,
        }
    return result


def rank(tables: list[dict[str, Score]], tasks: tuple[str, ...]) -> list[dict]:
    entries = [
        {
            "model": table[tasks[0]].model_key,
            "mean": sum((table[task].value for task in tasks), Decimal(0)) / len(tasks),
        }
        for table in tables
    ]
    return sorted(entries, key=lambda entry: (-entry["mean"], entry["model"]))


def study_inputs(snapshot: StudySnapshot):
    expected = defaultdict(dict)
    for row in snapshot.scores:
        expected[row.task][row.model_key, row.task] = row
    groups, incomplete = cohorts(snapshot)
    if not groups:
        raise ValueError("no complete set of NanoBEIR scores")
    return make_index(snapshot), expected, groups, incomplete
