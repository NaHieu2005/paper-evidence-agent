import argparse
from contextlib import nullcontext
from pathlib import Path
import sys

from pydantic import ValidationError

from .benchmark import BenchmarkSuite, benchmark, digest
from .corpus import BM25, ingest
from .offline import DEMO_QUESTION, MISSING_QUESTION, FixtureProvider
from .output import json_text, publish, run_artifacts
from .providers import ChatCompletions, ProviderError
from .schema import Corpus, Limits
from .workflow import Workflow


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "hefl"
SUITE = ROOT / "fixtures" / "benchmark.json"


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(prog="python -m paper_evidence")
    commands = cli.add_subparsers(dest="command", required=True)

    ingest_cli = commands.add_parser("ingest", help="bundle a local corpus into a JSON snapshot")
    ingest_cli.add_argument("--corpus", type=Path, required=True)
    ingest_cli.add_argument("--synthetic", action="store_true", help="mark simulated documents")
    ingest_cli.add_argument("--output", type=Path, required=True, help="new snapshot directory")

    for command, help_text in (
        ("demo", "run the bundled synthetic feedback example"),
        ("run", "answer a question using a local corpus"),
        ("benchmark", "evaluate agent, one-pass RAG, and the no-feedback ablation"),
    ):
        sub = commands.add_parser(command, help=help_text)
        sub.add_argument("--output", type=Path, required=True, help="new output directory")
        sub.add_argument("--max-searches", type=int, default=8)
        sub.add_argument("--max-reads", type=int, default=3 if command == "benchmark" else 12)
        sub.add_argument("--max-records", type=int, default=24)
        sub.add_argument("--max-reviews", type=int, default=2)
        sub.add_argument("--max-model-calls", type=int, default=40)
        if command == "demo":
            sub.add_argument("--missing", action="store_true", help="demo the unresolved baseline example")
            continue

        sub.add_argument("--provider", choices=("offline", "llm"), default="offline")
        sub.add_argument("--timeout", type=float, default=30.0, help="HTTP phase timeout in seconds")
        source = sub.add_mutually_exclusive_group()
        source.add_argument("--corpus", type=Path, help="directory of local Markdown/TXT papers")
        source.add_argument("--index", type=Path, help="corpus.json from ingest")
        if command == "run":
            sub.add_argument("--question", required=True)
            sub.add_argument("--mode", choices=("agent", "rag", "no-feedback"), default="agent")
        else:
            sub.add_argument("--suite", type=Path, default=SUITE)
    return cli


def load_corpus(args) -> Corpus:
    if getattr(args, "index", None):
        return Corpus.model_validate_json(args.index.read_text(encoding="utf-8-sig"))
    if getattr(args, "corpus", None):
        synthetic = args.corpus.resolve() == FIXTURE.resolve() or getattr(args, "synthetic", False)
        return ingest(args.corpus, synthetic=synthetic)
    return ingest(FIXTURE, synthetic=True)


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.output.exists():
            raise FileExistsError(f"output already exists: {args.output}")
        corpus = load_corpus(args)
        if args.command == "ingest":
            publish(args.output, {"corpus.json": json_text(corpus.model_dump())})
            print(f"Ingested {len(corpus.chunks)} sections | SHA-256 {digest(corpus)}")
            print(args.output / "corpus.json")
            return 0

        limits = Limits(
            searches=args.max_searches, reads=args.max_reads, records=args.max_records,
            reviews=args.max_reviews, model_calls=args.max_model_calls,
        )
        llm_mode = getattr(args, "provider", "offline") == "llm"
        if not llm_mode and corpus.kind != "synthetic":
            raise ValueError("offline mode uses the synthetic fixture. Select llm mode for local papers.")
        provider = ChatCompletions.from_environment(args.timeout) if llm_mode else nullcontext(FixtureProvider())
        with provider as model:
            workflow = Workflow(BM25(corpus), model, limits)
            if args.command == "benchmark":
                suite = BenchmarkSuite.model_validate_json(args.suite.read_text(encoding="utf-8-sig"))
                files = benchmark(workflow, corpus, suite)
                output_name = "evaluation.md"
            else:
                question = (
                    MISSING_QUESTION if args.missing else DEMO_QUESTION
                ) if args.command == "demo" else args.question
                state = workflow.run(question, getattr(args, "mode", "agent"))
                files = run_artifacts(state, corpus)
                output_name = "report.md"
        publish(args.output, files)
        print(args.output / output_name)
        return 0
    except ProviderError as exc:
        print(f"Run failed [{exc.code}] {exc}", file=sys.stderr)
    except ValidationError as exc:
        kinds = ", ".join(sorted({
            detail["type"] for detail in exc.errors(include_input=False, include_context=False)
        }))
        print(f"Run failed [validation] {kinds}", file=sys.stderr)
    except (OSError, ValueError) as exc:
        print(f"Run failed [input/output] {exc}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
