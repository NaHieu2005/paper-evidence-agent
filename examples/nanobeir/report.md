# NanoBEIR retrieval study

**Question** — Which retrieval models lead across all 13 NanoBEIR tasks on nDCG@10, and where does the lead change?

The frozen MTEB snapshot contains **676 published scores** across **13 NanoBEIR tasks**. Model revisions are grouped by the full vector of dataset revisions. Every row uses nDCG@10, the upstream `train` split and the `default` subset. [Pinned source](https://github.com/embeddings-benchmark/results/tree/63d8ecfe00d59c6ff6fab124aa24017d84d530fd)

Each macro-average gives the same weight to every dataset. Scores are reported on a 0–1 scale. Different evaluator versions are recorded, and the report includes a sensitivity check restricted to the largest same-version group in each dataset-revision cohort.

Models excluded for incomplete task coverage: **0**.

## Cohort C1 · 34 model revisions

| Rank | Model | Macro nDCG@10 |
| ---: | --- | ---: |
| 1 | [Qwen/Qwen3-Embedding-8B](https://github.com/embeddings-benchmark/results/tree/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/Qwen__Qwen3-Embedding-8B/4e423935c619ae4df87b646a3ce949610c66241c) | 0.71593 |
| 2 | [nvidia/NV-Embed-v2](https://github.com/embeddings-benchmark/results/tree/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/nvidia__NV-Embed-v2/7604d305b621f14095a1aa23d351674c2859553a) | 0.71462 |
| 3 | [Alibaba-NLP/gte-Qwen2-7B-instruct](https://github.com/embeddings-benchmark/results/tree/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/Alibaba-NLP__gte-Qwen2-7B-instruct/e26182b2122f4435e8b3ebecbf363990f409b45b) | 0.71393 |
| 4 | [DataScience-UIBK/uibk-embedding-v1](https://github.com/embeddings-benchmark/results/tree/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/DataScience-UIBK__uibk-embedding-v1/b18df82e77306006a1dd0162199f6dfeacb5492e) | 0.70550 |
| 5 | [Qwen/Qwen3-Embedding-4B](https://github.com/embeddings-benchmark/results/tree/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/Qwen__Qwen3-Embedding-4B/636cd9bf47d976946cdbb2b0c3ca0cb2f8eea5ff) | 0.70091 |

The macro leader is first or tied first on **0/13 tasks**.

Against the macro runner-up it wins **6**, ties **0** and loses **7** task comparisons. It stays first in **8/13** checks that remove one task at a time. Ties in the macro ranking are ordered by model ID.

With MTEB 2.26.30 held fixed, **17 model revisions** qualify. The leader of that subset is **Qwen/Qwen3-Embedding-8B** at **0.71593**.

## Cohort C2 · 18 model revisions

| Rank | Model | Macro nDCG@10 |
| ---: | --- | ---: |
| 1 | [infly/inf-retriever-v1](https://github.com/embeddings-benchmark/results/tree/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/infly__inf-retriever-v1/cb70ca7c31dfa866b2eff2dad229c144d8ddfd91) | 0.72041 |
| 2 | [codefuse-ai/F2LLM-v2-14B](https://github.com/embeddings-benchmark/results/tree/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/codefuse-ai__F2LLM-v2-14B/e42037a37e12999db44ce8e1a0e63c366c273f6a) | 0.70289 |
| 3 | [infly/inf-retriever-v1-1.5b](https://github.com/embeddings-benchmark/results/tree/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/infly__inf-retriever-v1-1.5b/c9c05c2dd50707a486966ba81703021ae2094a06) | 0.69703 |
| 4 | [codefuse-ai/F2LLM-v2-8B](https://github.com/embeddings-benchmark/results/tree/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/codefuse-ai__F2LLM-v2-8B/5ac7d57351026337281e8e6a23e05cce16e79415) | 0.69414 |
| 5 | [codefuse-ai/F2LLM-v2-4B](https://github.com/embeddings-benchmark/results/tree/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/codefuse-ai__F2LLM-v2-4B/e04d1a04f4a0e154bf43969d3dcc596bbd92b1f8) | 0.68903 |

The macro leader is first or tied first on **7/13 tasks**.

Against the macro runner-up it wins **8**, ties **0** and loses **5** task comparisons. It stays first in **13/13** checks that remove one task at a time. Ties in the macro ranking are ordered by model ID.

With MTEB 2.6.7 held fixed, **8 model revisions** qualify. The leader of that subset is **codefuse-ai/F2LLM-v2-14B** at **0.70289**.

## Best scores by task and revision cohort

| Task | C1 | C2 |
| --- | --- | --- |
| ArguAna counterarguments | 0.72112 · [Alibaba-NLP/gte-Qwen2-7B-instruct](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/Alibaba-NLP__gte-Qwen2-7B-instruct/e26182b2122f4435e8b3ebecbf363990f409b45b/NanoArguAnaRetrieval.json) | 0.77389 · [infly/inf-retriever-v1-1.5b](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/infly__inf-retriever-v1-1.5b/c9c05c2dd50707a486966ba81703021ae2094a06/NanoArguAnaRetrieval.json) |
| Climate-FEVER climate claims | 0.58541 · [IEITYuan/Yuan-embedding-2.0-en](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/IEITYuan__Yuan-embedding-2.0-en/b2fd15da3bcae3473c8529593825c15068f09fce/NanoClimateFeverRetrieval.json) | 0.48309 · [codefuse-ai/F2LLM-v2-0.6B](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/codefuse-ai__F2LLM-v2-0.6B/54b4e2dc74e01be7126d4cf5f016af6b21edc563/NanoClimateFeverRetrieval.json) |
| DBPedia entity search | 0.74851 · [nvidia/NV-Embed-v2](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/nvidia__NV-Embed-v2/7604d305b621f14095a1aa23d351674c2859553a/NanoDBPediaRetrieval.json) | 0.73450 · [infly/inf-retriever-v1](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/infly__inf-retriever-v1/cb70ca7c31dfa866b2eff2dad229c144d8ddfd91/NanoDBPediaRetrieval.json) |
| FEVER fact verification | 0.97219 · [nvidia/NV-Embed-v2](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/nvidia__NV-Embed-v2/7604d305b621f14095a1aa23d351674c2859553a/NanoFEVERRetrieval.json) | 0.97589 · [infly/inf-retriever-v1](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/infly__inf-retriever-v1/cb70ca7c31dfa866b2eff2dad229c144d8ddfd91/NanoFEVERRetrieval.json) |
| FiQA-2018 financial questions | 0.75104 · [Qwen/Qwen3-Embedding-4B](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/Qwen__Qwen3-Embedding-4B/636cd9bf47d976946cdbb2b0c3ca0cb2f8eea5ff/NanoFiQA2018Retrieval.json) | 0.69723 · [infly/inf-retriever-v1](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/infly__inf-retriever-v1/cb70ca7c31dfa866b2eff2dad229c144d8ddfd91/NanoFiQA2018Retrieval.json) |
| HotpotQA multi-hop questions | 0.94667 · [nvidia/NV-Embed-v2](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/nvidia__NV-Embed-v2/7604d305b621f14095a1aa23d351674c2859553a/NanoHotpotQARetrieval.json) | 0.90947 · [infly/inf-retriever-v1](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/infly__inf-retriever-v1/cb70ca7c31dfa866b2eff2dad229c144d8ddfd91/NanoHotpotQARetrieval.json) |
| MS MARCO passage search | 0.74278 · [codefuse-ai/F2LLM-4B](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/codefuse-ai__F2LLM-4B/9fe95901ed2b6b59dd7673d6e93c9d76766a1e25/NanoMSMARCORetrieval.json) | 0.72748 · [codefuse-ai/F2LLM-v2-14B](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/codefuse-ai__F2LLM-v2-14B/e42037a37e12999db44ce8e1a0e63c366c273f6a/NanoMSMARCORetrieval.json) |
| NFCorpus biomedical nutrition | 0.45459 · [nvidia/NV-Embed-v2](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/nvidia__NV-Embed-v2/7604d305b621f14095a1aa23d351674c2859553a/NanoNFCorpusRetrieval.json) | 0.47096 · [infly/inf-retriever-v1](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/infly__inf-retriever-v1/cb70ca7c31dfa866b2eff2dad229c144d8ddfd91/NanoNFCorpusRetrieval.json) |
| Natural Questions NQ | 0.82785 · [nvidia/NV-Embed-v2](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/nvidia__NV-Embed-v2/7604d305b621f14095a1aa23d351674c2859553a/NanoNQRetrieval.json) | 0.82586 · [codefuse-ai/F2LLM-v2-14B](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/codefuse-ai__F2LLM-v2-14B/e42037a37e12999db44ce8e1a0e63c366c273f6a/NanoNQRetrieval.json) |
| Quora question duplicates | 0.98175 · [codefuse-ai/F2LLM-4B](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/codefuse-ai__F2LLM-4B/9fe95901ed2b6b59dd7673d6e93c9d76766a1e25/NanoQuoraRetrieval.json) | 0.97739 · [codefuse-ai/F2LLM-v2-8B](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/codefuse-ai__F2LLM-v2-8B/5ac7d57351026337281e8e6a23e05cce16e79415/NanoQuoraRetrieval.json) |
| SCIDOCS scientific papers | 0.68215 · [IEITYuan/Yuan-embedding-2.0-en](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/IEITYuan__Yuan-embedding-2.0-en/b2fd15da3bcae3473c8529593825c15068f09fce/NanoSCIDOCSRetrieval.json) | 0.53331 · [infly/inf-retriever-v1](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/infly__inf-retriever-v1/cb70ca7c31dfa866b2eff2dad229c144d8ddfd91/NanoSCIDOCSRetrieval.json) |
| SciFact scientific claims | 0.86133 · [google/embeddinggemma-300m](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/google__embeddinggemma-300m/64614b0b8b64f0c6c1e52b07e4e9a4e8fe4d2da2/NanoSciFactRetrieval.json) | 0.86318 · [infly/inf-retriever-v1](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/infly__inf-retriever-v1/cb70ca7c31dfa866b2eff2dad229c144d8ddfd91/NanoSciFactRetrieval.json) |
| Touche Touché 2020 arguments | 0.66806 · [mteb/baseline-bm25s-subword](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/mteb__baseline-bm25s-subword/0_1_0/NanoTouche2020Retrieval.json) | 0.69525 · [mteb/baseline-bm25s](https://github.com/embeddings-benchmark/results/blob/63d8ecfe00d59c6ff6fab124aa24017d84d530fd/results/mteb__baseline-bm25s/0_1_10/NanoTouche2020Retrieval.json) |

Each winner links to its MTEB source file. The evidence CSV lists every score with model revision, dataset revision, evaluator version and upstream file SHA-256.

This is a reproducible analysis of published scores on NanoBEIR, a compact retrieval benchmark. The reported margins are descriptive. Evaluator versions, model training, prompts and execution settings can affect the rankings. The snapshot does not establish latency, cost or performance on full BEIR.

[Evidence CSV](evidence.csv) · [Full ranking and provenance](analysis.json) · [Feedback trace](trace.json) · [Paired retrieval evaluation](evaluation.md)
