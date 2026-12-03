# Paper Evidence Agent

Paper Evidence Agent turns a question about a local paper collection into a report whose empirical findings link back to quoted sections. It compares one-pass RAG with a four-role workflow that can request missing experimental details, search again, and revise the report. Its first demo uses synthetic homomorphic encryption and federated learning (HE-FL) measurements.

## Quick start

Run the commands from the project root with Python 3.11 or newer. The example results were generated on Python 3.13.3. Installation uses the pinned runtime and test dependencies in [requirements.lock.txt](requirements.lock.txt).

PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe -m paper_evidence demo --max-reads 3 --output runs/demo
.\.venv\Scripts\python.exe -m pytest -q --basetemp runs/pytest
```

Bash

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock.txt
python -m paper_evidence demo --max-reads 3 --output runs/demo
python -m pytest -q --basetemp runs/pytest
```

Use the active environment's `python` for the commands below. On PowerShell you can run `./.venv/Scripts/Activate.ps1` or use `.\.venv\Scripts\python.exe` directly. Each CLI command publishes to a fresh output directory. The offline demo needs only the installed dependencies and local fixture.

## Workflow

```mermaid
flowchart LR
    Q[Question] --> P[Planner]
    P -->|Subquestions and required fields| R[Researcher]
    R -->|Cited evidence| W[Writer]
    W -->|Draft findings| V[Verifier]
    V -->|Missing field and search hint| R
    V -->|Resolved or stop condition| O[Report and open questions]
    R <-->|Search, read, record| C[(Local corpus and evidence)]
```

- **Planner** defines subquestions and the fields needed for each answer. **Researcher** chooses one of four actions for each decision, using the plan, registered search and read results, existing evidence, and the verifier's request. The only tools are section search, section read, and evidence recording.
- **Writer** creates structured findings and cites evidence for every populated field. **Verifier** checks citation IDs, actual reads, and quotations using whitespace normalization. Each populated field must appear in the quotation. Joining two sections requires an explicitly shared method and experiment within one document.
- **LLM review** checks whether the cited context supports a finding and whether it answers the question. Its structured verdict can request more evidence or reject the claim. This judgment can be wrong. The deterministic provenance gate still applies.
- The Python state machine keeps routing, budgets and transitions visible in [workflow.py](paper_evidence/workflow.py). This workflow needs one conditional loop and no concurrent branches, so a direct state machine keeps debugging and tests simple. Role prompts, the retriever protocol, the provider protocol and tool schemas can be changed independently.

An agent run allows up to eight searches, twelve section reads, twenty-four evidence attempts, two feedback rounds and forty provider calls by default. The benchmark defaults to a shared three-read cap. Identical normalized queries and repeat reads are blocked. A review pass with zero new evidence ends the loop. The trace records tool calls, source IDs, structured feedback fields and stop reasons. It contains no model reasoning transcript.

Each run produces `report.md` for findings and comparison limits, `evidence.json` for structured records and field-level citations, and `trace.json` for actions, budgets and usage. The report uses separate measurement groups when metric, unit, scope, direction, baseline or conditions differ.

## Three-minute demo

**0:00–0:45.** Run the fixture and show the first two results sections in the trace. FastSum reports full-round latency. Packed Updates reports a 40% reduction in encrypted upload size per client per round. Both measurements are synthetic.

```bash
python -m paper_evidence demo --max-reads 3 --output runs/live-demo
```

**0:45–1:30.** In `runs/live-demo/trace.json`, find the first Verifier event with `reason_code` set to `missing_fields`. It requests `baseline`. On the next round, Researcher changes its query to `Packed Updates baseline experimental setup` and reads `packed.experimental-setup.1`. In PowerShell, this filter shows the relevant events.

```powershell
$trace = Get-Content runs/live-demo/trace.json -Raw | ConvertFrom-Json
$trace.events | Where-Object {
    $_.action -in 'search_sections', 'read_section', 'route_to_researcher', 'check_claim'
} | Format-Table round, role, action, reason_code, query, source_ids
```

**1:30–2:15.** Open `runs/live-demo/report.md`. The Packed Updates row cites `E2` for the result and `E3` for the baseline of dense CKKS ciphertexts without packing and the client setup. Compare it with the FastSum row to explain why bytes per client upload and seconds per end-to-end round cannot be ranked directly.

**2:15–2:45.** Run the missing-comparator case. SparseLock's pilot notes omit the comparator. The follow-up produces zero new evidence records, so the report leaves the missing baseline in Open Questions.

```bash
python -m paper_evidence demo --missing --max-reads 3 --output runs/live-missing
```

Generated examples are available for the [resolved report](examples/demo/report.md), [feedback trace](examples/demo/trace.json) and [unresolved report](examples/missing-baseline/report.md).

## Local documents and an LLM endpoint

Ingest creates a reproducible JSON snapshot with document IDs, titles, section labels, chunk IDs, text and optional URL/DOI. Each Markdown section is indexed separately, with fenced code and tables kept in their sections. A TXT file is one section. Optional leading metadata uses `title`, `url` and `doi` lines between two `---` separators. Use distinct filenames and meaningful Markdown headings. The CLI also accepts `--corpus` directly. The deterministic offline provider is scripted for the bundled synthetic papers.

```bash
python -m paper_evidence ingest --corpus fixtures/hefl --output runs/hefl-index
python -m paper_evidence ingest --corpus private-corpus/papers --output runs/paper-index
```

For local papers, set an OpenAI-compatible base URL ending in the API prefix, typically `/v1`, and a model identifier served by that endpoint. This example assumes an already running local server. The client adds `/chat/completions`. Set `LLM_API_KEY` in your environment if your server requires bearer authentication. Keep any private source files, credentials and generated results outside version control.

PowerShell

```powershell
$env:LLM_BASE_URL = 'http://127.0.0.1:8000/v1'
$env:LLM_MODEL = 'your-served-model'
python -m paper_evidence run --provider llm --index runs/paper-index/corpus.json --question "Which methods reduce encrypted update size, and under what conditions?" --output runs/llm-demo
```

Bash

```bash
export LLM_BASE_URL='http://127.0.0.1:8000/v1'
export LLM_MODEL='your-served-model'
python -m paper_evidence run --provider llm --index runs/paper-index/corpus.json \
  --question 'Which methods reduce encrypted update size, and under what conditions?' \
  --output runs/llm-demo
```

LLM mode passes relevant document text to the configured endpoint. The schema is included in each prompt and the response is validated locally. Set `--timeout` to change the HTTP phase timeout. Transport faults, invalid JSON and schema failures exit with an error before publishing artifacts. There is no mock fallback. Provider token counts are recorded when available. The HTTP contract, role routing and error paths were exercised through a mocked transport.

## Benchmark

```bash
python -m paper_evidence benchmark --index runs/hefl-index/corpus.json --max-reads 3 --output runs/eval
python -m paper_evidence benchmark --index runs/hefl-index/corpus.json --max-reads 12 --output runs/eval-full-batch
```

The [frozen suite](fixtures/benchmark.json) binds five questions to the corpus snapshot SHA-256 and labels expected sections, field values, findings and evidence sufficiency. All systems use the same question, corpus, BM25, answer format and section-read cap. RAG takes the entire available top-*k* batch from one question query, makes one answer call, and applies the deterministic citation gate. The no-feedback ablation runs the same agent roles as the full workflow, with research feedback disabled. On LLM runs the agent variants use a semantic reviewer, so the RAG comparison measures the two complete systems. The ablation isolates the feedback option within the agent system.

The evaluation counts source coverage by section ID and field coverage by labeled (section, field, normalized value) triples. It separates accepted evidence from fields actually cited in published findings. Invalid citation pointers are counted over all pointers in the final draft before filtering, and invalid quotes over attempted evidence records. An unread source makes the quote invalid for that run. Published findings are matched to exact normalized human labels. A correct abstention means an insufficient case has zero published findings and a recorded open question. The JSON records per-question counts, section IDs, stop reasons, workflow latency, source words and any available token usage.

### Measured offline results

| System | Labeled fields published | Unsupported published findings | Correct abstentions | Searches / reads / provider calls |
| --- | ---: | ---: | ---: | ---: |
| One-pass RAG | 25/41 | 0/3 | 2/2 | 5 / 14 / 5 |
| Agent with feedback disabled | 25/41 | 0/3 | 2/2 | 4 / 8 / 33 |
| Agent with feedback | 34/41 | 0/4 | 2/2 | 6 / 10 / 44 |

- **Split evidence.** Both full-agent and RAG runs read three sections on the comparison question. Feedback recovered the setup section, raising published coverage from 8/17 fields for RAG and the ablation to 17/17 for the full agent. The full agent used two searches and thirteen fixture-provider calls. RAG used one search and one fixture-provider call.
- **A sufficient first batch.** Both workflows published all eight labeled fields for FastSum timing. RAG needed one provider call and the agent needed seven. For a direct lookup with good initial results, one-pass RAG reduces orchestration overhead.
- **Evidence absent.** Both workflows abstained on the SparseLock comparator. The agent spent two searches and eleven fixture-provider calls. RAG used one of each.
- **Larger read cap.** With a twelve-section cap, one-pass RAG retrieved the setup and published 34/41 fields across the suite, matching the full agent. The actual totals were twenty-one RAG reads and ten agent reads. This fixture illustrates the trade-off between a wider first batch and targeted follow-up.

Per-question tables, citation and quote denominators, and measured local timings are available for the [three-read run](examples/benchmark/evaluation.md) and [twelve-read run](examples/benchmark-full-batch/evaluation.md). These single-machine timings include fixture decisions and local workflow work. The fixture results measure behavior on synthetic inputs. No real papers or live LLM endpoint were used for these results.

### Run a real-paper evaluation

Use five to eight papers or permitted excerpts, then freeze ten to fifteen independently labeled questions and a corpus snapshot. Use the printed snapshot hash as `corpus_sha256` and the section IDs from `corpus.json` as the keys under each case's `evidence`. Follow the fixture schema for `findings` and `enough_evidence`. Keep the suite fixed across modes, inspect label disagreements manually, and report source-read budget, provider usage and latency alongside coverage.

```bash
python -m paper_evidence benchmark --provider llm --index runs/paper-index/corpus.json \
  --suite private-corpus/benchmark.json --max-reads 12 --output runs/real-eval
```

## Scope and references

BM25 uses literal lexical matches, and this MVP preserves complete sections. Split unusually long text into Markdown sections before passing them to a context-limited model. Literal quotations and fixed measurement fields are conservative, especially when a paper expresses the same experiment differently across sections. PDF ingestion, scanned-PDF OCR and online academic search are outside the current implementation.

The architecture references informed the design. The implementation in this workspace was written independently.

- GPT Researcher illustrates orchestration and staged review using its [orchestrator](https://github.com/assafelovic/gpt-researcher/blob/master/multi_agents/agents/orchestrator.py), [researcher](https://github.com/assafelovic/gpt-researcher/blob/master/multi_agents/agents/researcher.py), and [reviewer](https://github.com/assafelovic/gpt-researcher/blob/master/multi_agents/agents/reviewer.py).
- Open Deep Research illustrates bounded tool delegation and stopping in its [supervisor and tool loop](https://github.com/langchain-ai/open_deep_research/blob/main/src/open_deep_research/deep_researcher.py).
- Stanford STORM illustrates staged [knowledge curation](https://github.com/stanford-oval/storm/blob/main/knowledge_storm/storm_wiki/modules/knowledge_curation.py), [outline generation](https://github.com/stanford-oval/storm/blob/main/knowledge_storm/storm_wiki/modules/outline_generation.py), and [article generation](https://github.com/stanford-oval/storm/blob/main/knowledge_storm/storm_wiki/modules/article_generation.py).
- The implementation uses [Pydantic 2.11 models](https://pydantic.dev/docs/validation/2.11/concepts/models/) and [HTTPX timeouts](https://www.python-httpx.org/advanced/timeouts/).
