---
title: Packed update study (synthetic)
---
# Packed update study (synthetic)

## Results

Packed Updates reduces encrypted update size in federated learning. The communication result for encrypted federated learning is for experiment Pack-A.

- Method: Packed Updates
- Experiment: Pack-A
- Metric: encrypted update size
- Unit: bytes
- Value: 40%
- Direction: reduction
- Scope: client upload per round

## Experimental setup

Pack-A protocol metadata records the comparator for Packed Updates.

- Method: Packed Updates
- Experiment: Pack-A
- Baseline: dense CKKS ciphertexts without packing
- Conditions: 10 clients and fixed CKKS parameters
