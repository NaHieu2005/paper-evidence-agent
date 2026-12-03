# NanoBEIR research workflow evaluation

All modes use the same BM25 index, initial query and maximum of 13 section reads. RAG reads its initial batch. Both agent modes select requested score sections. The full agent can look up missing datasets after the coverage check. All three use the same score verifier and ranking arithmetic.

A correct answer matches every model mean and rank in the independently calculated full-matrix reference. An unsupported request counts as correct when the workflow abstains. A row is covered when its score and provenance match the frozen snapshot.

| Mode | Correct cases | Verified rows | Search / read calls |
| --- | ---: | ---: | ---: |
| rag | 11/12 | 1612/1664 | 10 / 73 |
| no-feedback | 11/12 | 1612/1664 | 10 / 31 |
| agent | 12/12 | 1664/1664 | 11 / 32 |

## Per question

| Case | Mode | Verified rows | Correct | Stop reason |
| --- | --- | ---: | --- | --- |
| all-tasks | rag | 624/676 | no | incomplete_evidence |
| all-tasks | no-feedback | 624/676 | no | incomplete_evidence |
| all-tasks | agent | 676/676 | yes | complete |
| scientific-claims | rag | 52/52 | yes | complete |
| scientific-claims | no-feedback | 52/52 | yes | complete |
| scientific-claims | agent | 52/52 | yes | complete |
| scientific-search | rag | 104/104 | yes | complete |
| scientific-search | no-feedback | 104/104 | yes | complete |
| scientific-search | agent | 104/104 | yes | complete |
| health-science | rag | 104/104 | yes | complete |
| health-science | no-feedback | 104/104 | yes | complete |
| health-science | agent | 104/104 | yes | complete |
| fact-verification | rag | 104/104 | yes | complete |
| fact-verification | no-feedback | 104/104 | yes | complete |
| fact-verification | agent | 104/104 | yes | complete |
| arguments | rag | 104/104 | yes | complete |
| arguments | no-feedback | 104/104 | yes | complete |
| arguments | agent | 104/104 | yes | complete |
| question-answering | rag | 104/104 | yes | complete |
| question-answering | no-feedback | 104/104 | yes | complete |
| question-answering | agent | 104/104 | yes | complete |
| finance-entities | rag | 104/104 | yes | complete |
| finance-entities | no-feedback | 104/104 | yes | complete |
| finance-entities | agent | 104/104 | yes | complete |
| web-questions | rag | 104/104 | yes | complete |
| web-questions | no-feedback | 104/104 | yes | complete |
| web-questions | agent | 104/104 | yes | complete |
| four-domains | rag | 208/208 | yes | complete |
| four-domains | no-feedback | 208/208 | yes | complete |
| four-domains | agent | 208/208 | yes | complete |
| latency | rag | n/a | yes | unsupported_protocol |
| latency | no-feedback | n/a | yes | unsupported_protocol |
| latency | agent | n/a | yes | unsupported_protocol |
| test-split | rag | n/a | yes | unsupported_protocol |
| test-split | no-feedback | n/a | yes | unsupported_protocol |
| test-split | agent | n/a | yes | unsupported_protocol |
