# Paper Evidence Agent report

> Synthetic fixture. All studies, methods and measurements in this report are simulated.

**Question** — Which methods reduce encrypted update size in federated learning, and can we directly compare the communication overhead and round latency results?

## Reported findings

Each row records a result as reported in its cited source. The value retains the reported form.

| Method | Metric | Value | Direction | Unit | Scope | Baseline | Conditions | Experiment |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FastSum [E1](#e1) | round latency [E1](#e1) | 18 [E1](#e1) | Unknown | seconds [E1](#e1) | end-to-end round [E1](#e1) | serial encrypted aggregation [E1](#e1) | 8 clients on a local network [E1](#e1) | Time-A [E1](#e1) |
| Packed Updates [E2](#e2) [E3](#e3) | encrypted update size [E2](#e2) | 40% [E2](#e2) | reduction [E2](#e2) | bytes [E2](#e2) | client upload per round [E2](#e2) | dense CKKS ciphertexts without packing [E3](#e3) | 10 clients and fixed CKKS parameters [E3](#e3) | Pack-A [E2](#e2) [E3](#e3) |

## Comparison limits

- FastSum — metric = round latency, unit = seconds, scope = end-to-end round, direction = unknown, baseline = serial encrypted aggregation, conditions = 8 clients on a local network.
- Packed Updates — metric = encrypted update size, unit = bytes, scope = client upload per round, direction = reduction, baseline = dense CKKS ciphertexts without packing, conditions = 10 clients and fixed CKKS parameters.

The groups differ in metric, unit, scope, direction, baseline, conditions and cannot be ranked directly.

## Open questions

No unresolved questions were recorded for the findings above.

## Evidence index

- <a id="e1"></a>**E1** · FastSum timing study (synthetic) · Timing · `fastsum.timing.1`
  > - Method: FastSum
  > - Experiment: Time-A
  > - Baseline: serial encrypted aggregation
  > - Metric: round latency
  > - Unit: seconds
  > - Value: 18
  > - Scope: end-to-end round
  > - Conditions: 8 clients on a local network
- <a id="e2"></a>**E2** · Packed update study (synthetic) · Results · `packed.results.1`
  > - Method: Packed Updates
  > - Experiment: Pack-A
  > - Metric: encrypted update size
  > - Unit: bytes
  > - Value: 40%
  > - Direction: reduction
  > - Scope: client upload per round
- <a id="e3"></a>**E3** · Packed update study (synthetic) · Experimental setup · `packed.experimental-setup.1`
  > - Method: Packed Updates
  > - Experiment: Pack-A
  > - Baseline: dense CKKS ciphertexts without packing
  > - Conditions: 10 clients and fixed CKKS parameters
