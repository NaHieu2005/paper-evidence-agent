# DictPFL research pilot

This experiment asks when a shared pruning mask can save a CKKS ciphertext, how much a shorter modulus chain saves in an addition-only workload, and what evidence a collective-decryption extension would require. The pilot uses real TenSEAL CKKS operations and synthetic data. The research review attaches each proposal to the paper, a source-code reference, or the measured trial file.

## Reproduce

Run from the project root in a Python 3.11+ environment.

```bash
python -m pip install -r requirements.lock.txt -r experiments/dictpfl/requirements.txt
python -m experiments.dictpfl.ckks_pilot --output runs/dictpfl-pilot
python -m experiments.dictpfl.review --pilot runs/dictpfl-pilot/results.json --output runs/dictpfl-review
```

With a configured OpenAI-compatible endpoint, append `--provider llm` to the second command and use a fresh output path. The review restricts proposals to the measured scope, checks the citations and can request one revision. The example LLM run used Qwen3-1.7B locally.

## Experimental design

The toy model freezes a base weight matrix and dictionary while learning an additive lookup table. Three equal-size clients train on different synthetic partitions. Disjoint synthetic calibration data defines a static ordered mask shared by all clients. Updates are encrypted, serialized, added under a public-only server context and verified after aggregate decryption. The pilot runs five configurations on each of three seeds for 24 rounds.

The reference retains 4,224 of 14,080 lookup entries using 4,096 slots per ciphertext. The same-bucket control keeps 4,160 active entries, while the slot-aligned condition crosses to 4,096. The second comparison uses CKKS modulus chains of `[60, 40, 40, 60]` and `[60, 40, 60]` at the same ring degree and scale. It compares two constructed TenSEAL profiles. DictPFL's official OpenFHE example already defaults to depth one. [Official source](https://github.com/loopleap-lab/DictPFL/blob/67d7f548f6217d7fee6d71f57cdc2bf805239e4c/openfhe/main.cpp#L160-L217)

The prespecified screens are aggregate absolute error below `1e-6` and at most 5% relative increase in held-out MSE on each seed. Uplink size is the sum of serialized payloads from the three clients. Timing measures local CKKS work, including serialization and deserialization. The test does not replay the paper's ViT, TIP/HRC schedules, OpenFHE timing or network.

For the third question, the review records a prospective collective-decryption evaluation. The paper's trusted-authority and semi-honest-server assumptions and POSEIDON's multiparty setup motivate this study. The current pilot uses a separate local keyholder and gives no empirical result for threshold decryption. [DictPFL system and threat model](https://papers.nips.cc/paper_files/paper/2025/file/adb02256990eb4369268d554fbfc287f-Paper-Conference.pdf#page=4) · [POSEIDON](https://www.ndss-symposium.org/ndss-paper/poseidon-privacy-preserving-federated-neural-network-learning/)

- [Measured report](../../examples/dictpfl/pilot/report.md) and [per-seed measurements](../../examples/dictpfl/pilot/trials.csv)
- [Three research proposals](../../examples/dictpfl/review/research.md) and [review trace](../../examples/dictpfl/review/trace.json)
