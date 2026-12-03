"""Import complete NanoBEIR observations from a pinned MTEB results checkout."""

from collections import defaultdict
from decimal import Decimal
from hashlib import sha1, sha256
import json
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from .schema import Schema, Text


UPSTREAM = "https://github.com/embeddings-benchmark/results"
TASKS = {
    "NanoArguAnaRetrieval": "ArguAna counterarguments",
    "NanoClimateFeverRetrieval": "Climate-FEVER climate claims",
    "NanoDBPediaRetrieval": "DBPedia entity search",
    "NanoFEVERRetrieval": "FEVER fact verification",
    "NanoFiQA2018Retrieval": "FiQA-2018 financial questions",
    "NanoHotpotQARetrieval": "HotpotQA multi-hop questions",
    "NanoMSMARCORetrieval": "MS MARCO passage search",
    "NanoNFCorpusRetrieval": "NFCorpus biomedical nutrition",
    "NanoNQRetrieval": "Natural Questions NQ",
    "NanoQuoraRetrieval": "Quora question duplicates",
    "NanoSCIDOCSRetrieval": "SCIDOCS scientific papers",
    "NanoSciFactRetrieval": "SciFact scientific claims",
    "NanoTouche2020Retrieval": "Touche Touché 2020 arguments",
}
GitHash = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class Score(Schema):
    source_path: Text
    sha256: Sha256
    dataset_revision: GitHash
    evaluator: Text
    value: Decimal = Field(ge=0, le=1, allow_inf_nan=False)

    @model_validator(mode="after")
    def check_source_path(self):
        parts = PurePosixPath(self.source_path).parts
        if (
            len(parts) != 4 or parts[0] != "results" or ".." in parts
            or PurePosixPath(parts[-1]).suffix != ".json" or self.task not in TASKS
            or "\\" in self.source_path
        ):
            raise ValueError("unexpected NanoBEIR score source path")
        return self

    @property
    def model(self) -> str:
        return self.source_path.split("/")[1].replace("__", "/", 1)

    @property
    def model_revision(self) -> str:
        return self.source_path.split("/")[2]

    @property
    def model_key(self) -> tuple[str, str]:
        return self.model, self.model_revision

    @property
    def task(self) -> str:
        return PurePosixPath(self.source_path).stem


class StudySnapshot(Schema):
    commit: GitHash
    suite: Literal["NanoBEIR"] = "NanoBEIR"
    metric: Literal["ndcg_at_10"] = "ndcg_at_10"
    split: Literal["train"] = "train"
    subset: Literal["default"] = "default"
    scores: list[Score] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_measurements(self):
        keys = {(score.model_key, score.task) for score in self.scores}
        if len(keys) != len(self.scores):
            raise ValueError("duplicate model revision and task")
        return self

    def source_url(self, row: Score) -> str:
        return f"{UPSTREAM}/blob/{self.commit}/{row.source_path}"


def git_blob_id(content: bytes) -> str:
    return sha1(f"blob {len(content)}\0".encode("ascii") + content).hexdigest()


def import_results(checkout: Path, commit: str, expected_blobs: dict[str, str]) -> StudySnapshot:
    records = []
    for relative_path, object_id in sorted(expected_blobs.items()):
        path = checkout / relative_path
        raw = path.read_bytes()
        if git_blob_id(raw) != object_id:
            raw = raw.replace(b"\r\n", b"\n")
        if git_blob_id(raw) != object_id:
            raise ValueError(f"score file differs from the pinned Git snapshot: {relative_path}")
        data = json.loads(raw, parse_float=Decimal)
        matching = [
            row for row in data["scores"].get("train", [])
            if row.get("hf_subset") == "default"
        ]
        if data["task_name"] != path.stem or len(matching) != 1:
            raise ValueError(f"unexpected NanoBEIR task, split or subset in {path}")
        value = matching[0]["ndcg_at_10"]
        if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
            raise ValueError(f"invalid nDCG@10 in {path}")
        records.append(Score(
            source_path=relative_path,
            sha256=sha256(raw).hexdigest(),
            dataset_revision=data["dataset_revision"],
            evaluator=data["mteb_version"],
            value=Decimal(value),
        ))
    return StudySnapshot(commit=commit, scores=records)


def cohorts(snapshot: StudySnapshot):
    """Group complete model evaluations by their ordered task-revision vector."""
    by_model = defaultdict(dict)
    for row in snapshot.scores:
        by_model[row.model_key][row.task] = row

    groups = defaultdict(list)
    incomplete = []
    for model_key, rows in sorted(by_model.items()):
        missing = sorted(TASKS.keys() - rows.keys())
        if missing:
            incomplete.append({"model": list(model_key), "missing_tasks": missing})
            continue
        signature = tuple(rows[task].dataset_revision for task in TASKS)
        groups[signature].append(model_key)

    ordered = sorted(groups.items(), key=lambda entry: (-len(entry[1]), entry[0]))
    return {
        f"C{index}": {
            "revisions": dict(zip(TASKS, signature)),
            "models": models,
        }
        for index, (signature, models) in enumerate(ordered, 1)
    }, incomplete
