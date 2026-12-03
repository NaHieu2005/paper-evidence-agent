# NanoBEIR research proposal

**Question** — Does cohort C2's macro leader warrant a single-model recommendation?

**Decision policy** — Prioritize one model when the macro advantage exceeds 0.005 nDCG@10 and the lead holds in at least 80% of leave-one-task-out checks. These thresholds define the demo's screening policy.

## Provisional proposal and assessment

The macro-average nominates **infly/inf-retriever-v1** (0.72041) ahead of **codefuse-ai/F2LLM-v2-14B** (0.70289). The advantage is **0.01752** and the original leader stays first in **13/13** leave-one-task-out checks.

Against the runner-up, it wins **8**, ties **0**, and loses **5** of the 13 pairwise task comparisons.

## Verified recommendation

**Prioritize one model for a held-out validation**.

- **infly/inf-retriever-v1** — macro nDCG@10 0.72041.

## Next experiment

Test whether the provisional leader's advantage persists on a held-out retrieval workload. Freeze one corpus, set of labeled queries and relevance judgments. Run the proposed candidates and the current runner-up on the same inputs and collect per-query nDCG@10. Use the runner-up as the primary comparator.

Use paired bootstrap intervals over queries for the primary gap. Require the lower 95% confidence bound to exceed 0.005 before concluding a practically meaningful advantage. The held-out experiment is proposed work.

Proposal engine: Qwen3-1.7B-Q4_K_M via the configured endpoint. Python checks the arithmetic and the proposal against the fixed policy.

[Verified source rows](evidence.csv) · [Decision and policy](decision.json) · [Run trace](trace.json)
