"""Auditable reports and a paired retrieval evaluation for the NanoBEIR study."""

from collections import Counter
import csv
from decimal import Decimal
from io import StringIO
import json
from statistics import mean

from .output import counts, json_text, md
from .study import QUESTIONS, StudyRun, collect, study_inputs
from .study_data import Score, StudySnapshot, TASKS, UPSTREAM


MODES = ("rag", "no-feedback", "agent")


def export_study(snapshot: StudySnapshot, read_budget: int) -> dict[str, str]:
    retriever, expected, groups, incomplete = study_inputs(snapshot)
    cases = []
    main = None
    for question in QUESTIONS:
        runs = {
            mode: collect(retriever, expected, groups, question, mode=mode, read_budget=read_budget)
            for mode in MODES
        }
        gold = {key: row for task in question.tasks for key, row in expected[task].items()}
        cases.append({
            "case_id": question.case_id,
            "question": question.question,
            "tasks": list(question.tasks),
            "supported_scope": question.unsupported is None,
            "runs": {mode: evaluate(run, gold, groups, question.tasks) for mode, run in runs.items()},
        })
        if question == QUESTIONS[0]:
            main = runs["agent"]

    metadata = {
        "upstream_commit": snapshot.commit, "metric": snapshot.metric, "split": snapshot.split,
        "subset": snapshot.subset, "tasks": list(TASKS), "observations": len(snapshot.scores),
        "read_budget_per_case": read_budget,
    }
    analysis = {
        **metadata, "cohorts": groups, "incomplete_models": incomplete,
        "missing_tasks": main.missing_tasks, "results": main.rankings,
    }
    evaluation = {**metadata, "cases": cases}
    return {
        "report.md": render_report(snapshot, groups, main, incomplete),
        "evidence.csv": render_evidence(snapshot, groups, main.evidence),
        "analysis.json": json.dumps(analysis, ensure_ascii=False, indent=2, default=encode) + "\n",
        "trace.json": json_text({
            **metadata, "resources": study_resources(main), "stop_reason": main.state.stop_reason,
            "events": [event.model_dump(mode="json", exclude_none=True) for event in main.state.events],
        }),
        "evaluation.json": json_text(evaluation),
        "evaluation.md": render_evaluation(cases, read_budget),
    }


def evaluate(run: StudyRun, gold: dict, groups: dict, tasks: tuple[str, ...]) -> dict:
    rows = {(row.model_key, row.task): row for row in run.evidence}
    verified = sum(rows.get(key) == reference for key, reference in gold.items())
    answer_correct = False
    if tasks and run.rankings:
        gold_rankings = {}
        for label, group in groups.items():
            expected = [
                (key, mean(gold[key, task].value for task in tasks)) for key in group["models"]
            ]
            gold_rankings[label] = sorted(expected, key=lambda item: (-item[1], item[0]))
        answer_correct = (
            run.rankings.keys() == gold_rankings.keys() and all(
                [(entry["model"], entry["mean"]) for entry in run.rankings[label]["rankings"]] == expected
                for label, expected in gold_rankings.items()
            )
        )
    elif not tasks:
        answer_correct = run.state.stop_reason == "unsupported_protocol" and not run.rankings

    return {
        "evidence_coverage": {"verified": verified, "total": len(gold)},
        "answer_correct": answer_correct,
        "published_ranking": bool(run.rankings),
        "missing_tasks": run.missing_tasks,
        "stop_reason": run.state.stop_reason,
        "resources": study_resources(run),
    }


def study_resources(run: StudyRun) -> dict:
    resources = counts(run.state)
    resources.pop("source_words_read")
    resources["source_bytes_read"] = sum(len(chunk.text.encode("utf-8")) for chunk in run.state.chunks_read.values())
    resources["verified_score_rows"] = len(run.evidence)
    return resources


def encode(value):
    if isinstance(value, Score):
        return value.model_dump(mode="json")
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f"cannot encode {type(value).__name__}")


def model_label(key: tuple[str, str], include_revision: bool = False) -> str:
    model, revision = key
    return md(f"{model} ({revision[:8]})" if include_revision else model)


def render_report(snapshot: StudySnapshot, groups: dict, run: StudyRun, incomplete: list) -> str:
    revision = f"{UPSTREAM}/tree/{snapshot.commit}"
    lines = [
        "# NanoBEIR retrieval study", "", f"**Question** — {md(run.state.question)}", "",
        f"The frozen MTEB snapshot contains **{len(snapshot.scores)} published scores** across "
        f"**{len(TASKS)} NanoBEIR tasks**. Model revisions are grouped by the full vector of dataset revisions. "
        f"Every row uses nDCG@10, the upstream `{snapshot.split}` split and the `{snapshot.subset}` subset. "
        f"[Pinned source]({revision})", "",
        "Each macro-average gives the same weight to every dataset. Scores are reported on a 0–1 scale. "
        "Different evaluator versions are recorded, and the report includes a sensitivity check restricted "
        "to the largest same-version group in each dataset-revision cohort.", "",
        f"Models excluded for incomplete task coverage: **{len(incomplete)}**.", "",
    ]
    if run.missing_tasks:
        lines += ["## Open questions", "", "A full-scope ranking requires scores for each requested task.", ""]
        lines.extend(f"- Missing evidence for {md(task)}." for task in run.missing_tasks)
        return "\n".join(lines) + "\n"

    model_paths = {row.model_key: row.source_path.rsplit("/", 1)[0] for row in run.evidence}
    model_counts = Counter(key[0] for key in model_paths)
    for label, result in run.rankings.items():
        group = groups[label]
        lines += [
            f"## Cohort {label} · {len(group['models'])} model revisions", "",
            "| Rank | Model | Macro nDCG@10 |",
            "| ---: | --- | ---: |",
        ]
        for index, entry in enumerate(result["rankings"][:5], 1):
            model = entry["model"]
            name = model_label(model, model_counts[model[0]] > 1)
            lines.append(f"| {index} | [{name}]({revision}/{model_paths[model]}) | {entry['mean']:.5f} |")

        leader = result["rankings"][0]["model"]
        wins = sum(any(row.model_key == leader for row in winners) for winners in result["task_winners"].values())
        leave_out = result["leave_one_task_out"]
        stable = sum(model == leader for model in leave_out.values())
        head = result["head_to_head"]
        lines += ["", f"The macro leader is first or tied first on **{wins}/{len(TASKS)} tasks**.", ""]
        if head:
            lines += [
                f"Against the macro runner-up it wins **{head.get('win', 0)}**, ties **{head.get('tie', 0)}** "
                f"and loses **{head.get('loss', 0)}** task comparisons. It stays first in "
                f"**{stable}/{len(leave_out)}** checks that remove one task at a time. "
                "Ties in the macro ranking are ordered by model ID.", "",
            ]
        sensitivity = result["same_evaluator"]
        if sensitivity:
            first = sensitivity["rankings"][0]
            lines += [
                f"With MTEB {sensitivity['version']} held fixed, "
                f"**{len(sensitivity['rankings'])} model revisions** qualify. "
                f"The leader of that subset is **{model_label(first['model'])}** at **{first['mean']:.5f}**.", "",
            ]

    lines += ["## Best scores by task and revision cohort", ""]
    labels = list(run.rankings)
    lines += [
        "| Task | " + " | ".join(labels) + " |",
        "| --- | " + " | ".join("---" for _ in labels) + " |",
    ]
    for task, label in TASKS.items():
        cells = []
        for cohort in labels:
            winners = run.rankings[cohort]["task_winners"][task]
            links = ", ".join(f"[{model_label(row.model_key)}]({snapshot.source_url(row)})" for row in winners)
            cells.append(f"{winners[0].value:.5f} · {links}")
        lines.append(f"| {md(label)} | " + " | ".join(cells) + " |")
    lines += [
        "", "Each winner links to its MTEB source file. The evidence CSV lists every score with "
        "model revision, dataset revision, evaluator version and upstream file SHA-256.", "",
        "This is a reproducible analysis of published scores on NanoBEIR, a compact retrieval benchmark. "
        "The reported margins are descriptive. Evaluator versions, model training, prompts and execution "
        "settings can affect the rankings. The snapshot does not establish latency, cost or performance on full BEIR.", "",
        "[Evidence CSV](evidence.csv) · [Full ranking and provenance](analysis.json) · "
        "[Feedback trace](trace.json) · [Paired retrieval evaluation](evaluation.md)",
    ]
    return "\n".join(lines) + "\n"


def render_evidence(snapshot: StudySnapshot, groups: dict, evidence: list[Score]) -> str:
    output = StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow([
        "cohort", "model", "model_revision", "task", "dataset_revision", "metric", "split",
        "subset", "score", "evaluator", "source_sha256", "source_url",
    ])
    model_groups = {model: label for label, group in groups.items() for model in group["models"]}
    for row in sorted(evidence, key=lambda row: (row.task, row.model_key)):
        writer.writerow([
            model_groups.get(row.model_key, "incomplete"), row.model, row.model_revision,
            row.task, row.dataset_revision, snapshot.metric, snapshot.split, snapshot.subset,
            row.value, row.evaluator, row.sha256, snapshot.source_url(row),
        ])
    return output.getvalue()


def render_evaluation(cases: list[dict], read_budget: int) -> str:
    lines = [
        "# NanoBEIR research workflow evaluation", "",
        f"All modes use the same BM25 index, initial query and maximum of {read_budget} section reads. "
        "RAG reads its initial batch. Both agent modes select requested score sections. "
        "The full agent can look up missing datasets after the coverage check. "
        "All three use the same score verifier and ranking arithmetic.",
        "", "A correct answer matches every model mean and rank in the independently calculated full-matrix reference. "
        "An unsupported request counts as correct when the workflow abstains. A row is covered when its "
        "score and provenance match the frozen snapshot.", "",
        "| Mode | Correct cases | Verified rows | Search / read calls |",
        "| --- | ---: | ---: | ---: |",
    ]
    for mode in MODES:
        runs = [case["runs"][mode] for case in cases]
        good = sum(row["answer_correct"] for row in runs)
        verified = sum(row["evidence_coverage"]["verified"] for row in runs)
        total = sum(row["evidence_coverage"]["total"] for row in runs)
        searches = sum(row["resources"]["search_sections"] for row in runs)
        reads = sum(row["resources"]["read_section"] for row in runs)
        lines.append(f"| {mode} | {good}/{len(runs)} | {verified}/{total} | {searches} / {reads} |")

    lines += [
        "", "## Per question", "",
        "| Case | Mode | Verified rows | Correct | Stop reason |",
        "| --- | --- | ---: | --- | --- |",
    ]
    for case in cases:
        for mode, run in case["runs"].items():
            coverage = run["evidence_coverage"]
            verdict = "yes" if run["answer_correct"] else "no"
            fraction = f"{coverage['verified']}/{coverage['total']}" if coverage["total"] else "n/a"
            lines.append(f"| {case['case_id']} | {mode} | {fraction} | {verdict} | {run['stop_reason']} |")
    return "\n".join(lines) + "\n"
