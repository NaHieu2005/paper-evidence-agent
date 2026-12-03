# Benchmark results

Synthetic corpus. Offline runs test workflow behavior. LLM runs on this suite would measure performance on a toy corpus.

Provider **offline** · 5 questions · shared maximum of 3 read sections per question.

Every system uses BM25 and the same deterministic citation gate. RAG makes one search and one answer call. The two agent variants share the review path. Only the full agent can search again after review.

Coverage uses labeled section IDs and (section, field, normalized value) triples. The tables show counts as numerator/denominator. A zero denominator means the metric is inapplicable.

| System | Sections read | Fields collected | Fields published | Invalid draft citations | Invalid quotes | Unsupported results | Correct abstentions | Search / read / provider calls | Total ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rag | 6/7 | 39/41 | 25/41 | 0/41 | 0/6 | 0/3 | 2/2 | 5 / 14 / 5 | 4.685 |
| no-feedback | 6/7 | 39/41 | 25/41 | 0/41 | 0/6 | 0/3 | 2/2 | 4 / 8 / 33 | 3.942 |
| agent | 7/7 | 41/41 | 34/41 | 0/45 | 0/7 | 0/4 | 2/2 | 6 / 10 / 44 | 5.579 |

## Per question

| Case | System | Sections read | Fields collected | Fields published | Invalid citations / quotes | Gold results found | Unsupported | Abstained | Search / read / provider calls | ms |
|---|---|---:|---:|---:|---|---:|---:|---|---:|---:|
| compare-metrics | rag | 2/3 | 15/17 | 8/17 | 0/15 · 0/2 | 1/2 | 0/1 | no | 1 / 3 / 1 | 2.356 |
| compare-metrics | no-feedback | 2/3 | 15/17 | 8/17 | 0/15 · 0/2 | 1/2 | 0/1 | no | 1 / 2 / 8 | 1.446 |
| compare-metrics | agent | 3/3 | 17/17 | 17/17 | 0/19 · 0/3 | 2/2 | 0/2 | no | 2 / 3 / 13 | 2.687 |
| missing-comparator | rag | 1/1 | 7/7 | 0/7 | 0/7 · 0/1 | 0/0 (n/a) | 0/0 (n/a) | yes | 1 / 3 / 1 | 0.723 |
| missing-comparator | no-feedback | 1/1 | 7/7 | 0/7 | 0/7 · 0/1 | 0/0 (n/a) | 0/0 (n/a) | yes | 1 / 2 / 7 | 0.647 |
| missing-comparator | agent | 1/1 | 7/7 | 0/7 | 0/7 · 0/1 | 0/0 (n/a) | 0/0 (n/a) | yes | 2 / 3 / 11 | 1.145 |
| timing-lookup | rag | 1/1 | 8/8 | 8/8 | 0/8 · 0/1 | 1/1 | 0/1 | no | 1 / 3 / 1 | 0.647 |
| timing-lookup | no-feedback | 1/1 | 8/8 | 8/8 | 0/8 · 0/1 | 1/1 | 0/1 | no | 1 / 2 / 7 | 0.756 |
| timing-lookup | agent | 1/1 | 8/8 | 8/8 | 0/8 · 0/1 | 1/1 | 0/1 | no | 1 / 2 / 7 | 0.712 |
| setup-lookup | rag | 2/2 | 9/9 | 9/9 | 0/11 · 0/2 | 1/1 | 0/1 | no | 1 / 3 / 1 | 0.816 |
| setup-lookup | no-feedback | 2/2 | 9/9 | 9/9 | 0/11 · 0/2 | 1/1 | 0/1 | no | 1 / 2 / 8 | 1.028 |
| setup-lookup | agent | 2/2 | 9/9 | 9/9 | 0/11 · 0/2 | 1/1 | 0/1 | no | 1 / 2 / 8 | 0.925 |
| out-of-corpus | rag | 0/0 (n/a) | 0/0 (n/a) | 0/0 (n/a) | 0/0 (n/a) · 0/0 (n/a) | 0/0 (n/a) | 0/0 (n/a) | yes | 1 / 2 / 1 | 0.143 |
| out-of-corpus | no-feedback | 0/0 (n/a) | 0/0 (n/a) | 0/0 (n/a) | 0/0 (n/a) · 0/0 (n/a) | 0/0 (n/a) | 0/0 (n/a) | yes | 0 / 0 / 3 | 0.065 |
| out-of-corpus | agent | 0/0 (n/a) | 0/0 (n/a) | 0/0 (n/a) | 0/0 (n/a) · 0/0 (n/a) | 0/0 (n/a) | 0/0 (n/a) | yes | 0 / 0 / 5 | 0.110 |

The JSON includes section IDs, stop reasons, sufficiency by question, evidence record calls, source word counts and token usage when provided. Unsupported results are published measurements without an exact normalized label match and can be audited against the frozen labels.
