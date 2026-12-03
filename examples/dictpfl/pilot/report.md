# DictPFL-inspired CKKS pilot

Synthetic frozen-dictionary regression with 3 clients, 24 rounds per trial and 3 seeds. Clients send only encrypted active lookup gradients in a shared order. The server holds a public context and sums the serialized updates. Timings describe local CKKS processing including serialization and deserialization.

| Setup | Active entries | Ciphertexts per client | Uplink bytes per round | Uplink change vs baseline | Held-out MSE change, median / worst | CKKS round ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline | 4,224 | 2 | 1,988,363 | -0.00% | +0.00% / +0.00% | 44.00 |
| same_bucket_control | 4,160 | 2 | 1,988,398 | +0.00% | +1.96% / +1.97% | 45.89 |
| slot_aligned | 4,096 | 1 | 994,113 | -50.00% | +3.82% / +3.97% | 22.69 |
| short_chain | 4,224 | 2 | 1,410,527 | -29.06% | -0.00% / +0.00% | 29.08 |
| both | 4,096 | 1 | 705,259 | -64.53% | +3.82% / +3.97% | 15.02 |

Largest absolute error against the plaintext average: **8.61e-09** (limit **1e-06**). The configurations meeting the predeclared **5% relative MSE** screen for all seeds are **same_bucket_control, slot_aligned, short_chain, both**.

The counts and byte sizes come from real TenSEAL CKKS operations. Uplink counts only the three client ciphertext payloads. Test MSE is for synthetic regression. The comparison uses static shared masks and addition-only aggregation, with aggregate decryption held by a separate local context. Full DictPFL training, adaptive pruning and key-distribution security require separate experiments.
