# DictPFL research review

The experiment uses real CKKS operations in a synthetic frozen-dictionary training workload. The research questions distinguish the published DictPFL method, local measurements, and validation work that has yet to run.

## Can pruning lookup-table gradients to a CKKS slot boundary reduce bytes while preserving utility?

**Verified evidence scope** — `pilot_support`.

- DictPFL keeps a common mask across clients so the same CKKS positions aggregate together. Its temporal pruning and reactivation use earlier global gradients and must remain comparable in a follow-up experiment. [DictPFL PrME pruning, slot alignment, TIP and HRC](https://papers.nips.cc/paper_files/paper/2025/file/adb02256990eb4369268d554fbfc287f-Paper-Conference.pdf#page=6)
- The official OpenFHE benchmark already uses ceiling division of parameter count by available slots to count ciphertexts. [DictPFL ciphertext counting and upload bytes](https://github.com/loopleap-lab/DictPFL/blob/67d7f548f6217d7fee6d71f57cdc2bf805239e4c/openfhe/main.cpp#L29-L53)
- Serialized uplink decreases by median 50.00% and worst held-out MSE increases by 3.97% across the synthetic seed pairs. The MSE screen is 5.0%.

**Next experiment** — Compare unmodified PrME with a shared ciphertext-budget rule on the same ViT and client splits. Keep TIP, HRC and encryption parameters fixed. Report cumulative serialized bytes to a prespecified accuracy target, final accuracy, and per-round ciphertext counts.

## Can an addition-only CKKS aggregation use a shorter modulus chain, and does that beat upstream?

**Verified evidence scope** — `pilot_only`.

- The official code already defaults to multiplicative depth one and benchmarks addition and ciphertext-plaintext multiplication separately. [DictPFL OpenFHE depth-one benchmark and multiplication](https://github.com/loopleap-lab/DictPFL/blob/67d7f548f6217d7fee6d71f57cdc2bf805239e4c/openfhe/main.cpp#L160-L217)
- At fixed retained coordinates the shorter TenSEAL chain reduces median uplink by 29.06% within the synthetic pilot. This comparison uses two constructed TenSEAL configurations with addition-only aggregation.

**Next experiment** — Benchmark the official OpenFHE depth-one path first. Compare an addition-only profile under the same ring dimension and validated security policy. Measure ciphertext bytes, numerical error, and wall-clock time. Profile ciphertext-plaintext multiplication separately if weighting needs it.

## Can DictPFL use collective decryption if the single-authority trust assumption is unacceptable?

**Verified evidence scope** — `unmeasured`.

- The paper assumes a trusted key authority and a semi-honest server. It provides a protocol for sending encrypted local gradients and releasing the aggregate to clients. [DictPFL key authority and threat model](https://papers.nips.cc/paper_files/paper/2025/file/adb02256990eb4369268d554fbfc287f-Paper-Conference.pdf#page=4)
- POSEIDON is an example of federated training with multiparty HE under stated passive-adversary assumptions. Its published performance is from a different protocol. [POSEIDON multiparty HE and collective keys](https://www.ndss-symposium.org/ndss-paper/poseidon-privacy-preserving-federated-neural-network-learning/)

**Next experiment** — Specify the corruption and dropout assumptions, then prototype decryption of aggregates with OpenFHE's supported multiparty primitives. Measure setup and decryption cost, minimum cooperating clients and accuracy parity. Review leakage from released aggregates separately.

Proposal provider: Qwen3-1.7B-Q4_K_M.
