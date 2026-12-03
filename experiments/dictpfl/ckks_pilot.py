"""Factorial CKKS pilot for a synthetic, fixed-dictionary FL workload."""

import argparse
from collections import defaultdict
import csv
from dataclasses import asdict, dataclass
from io import StringIO
import math
import os
from pathlib import Path
import platform
from statistics import median
from time import perf_counter

# Keep small matrix products from spawning a BLAS thread pool by default.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np
import tenseal as ts

from paper_evidence.output import json_text, publish


CLIENTS = 3
RANK = 16
OUTPUTS = 880
RING_DEGREE = 8192
SLOTS = RING_DEGREE // 2
NOMINAL_KEEP = RANK * OUTPUTS * 3 // 10
ROUNDED_KEEP = NOMINAL_KEEP // SLOTS * SLOTS
REFERENCE_CHAIN = (60, 40, 40, 60)
SHORT_CHAIN = (60, 40, 60)
SEEDS = (101, 202, 303)
LEARNING_RATE = 0.2
MSE_LIMIT_PERCENT = 5.0
MAX_AVERAGE_ERROR = 1e-6


@dataclass(frozen=True)
class Setting:
    name: str
    retained: int
    chain: tuple[int, ...]


SETTINGS = (
    Setting("baseline", NOMINAL_KEEP, REFERENCE_CHAIN),
    Setting("same_bucket_control", (NOMINAL_KEEP + ROUNDED_KEEP) // 2, REFERENCE_CHAIN),
    Setting("slot_aligned", ROUNDED_KEEP, REFERENCE_CHAIN),
    Setting("short_chain", NOMINAL_KEEP, SHORT_CHAIN),
    Setting("both", ROUNDED_KEEP, SHORT_CHAIN),
)


def synthetic_problem(seed: int):
    rng = np.random.default_rng(seed)
    dictionary, _ = np.linalg.qr(rng.normal(size=(24, RANK)))
    frozen = rng.normal(0, 0.1, size=(24, OUTPUTS))
    target = rng.normal(0, 0.25, size=(RANK, OUTPUTS))
    true_weights = frozen + dictionary @ target

    def examples(count: int, scale: np.ndarray):
        x = rng.normal(size=(count, 24)) * scale
        y = x @ true_weights + rng.normal(0, 0.02, size=(count, OUTPUTS))
        return x @ dictionary, y - x @ frozen

    datasets = [examples(128, rng.uniform(0.75, 1.25, size=24)) for _ in range(CLIENTS)]
    calibration_x, calibration_y = examples(256, np.ones(24))
    test = examples(256, np.ones(24))
    # Every client derives the same mask ordering from disjoint synthetic calibration data.
    importance = np.abs(calibration_x.T @ calibration_y).ravel()
    order = np.argsort(-importance, kind="stable")
    return datasets, test, order


class EncryptedAverage:
    def __init__(self, bits: tuple[int, ...]):
        self.keyholder = ts.context(ts.SCHEME_TYPE.CKKS, RING_DEGREE,
                                    coeff_mod_bit_sizes=list(bits), n_threads=1)
        self.keyholder.global_scale = 2**40
        public_bytes = self.keyholder.serialize(save_secret_key=False, save_relin_keys=False)
        self.public_context = ts.context_from(public_bytes, n_threads=1)
        if self.public_context.has_secret_key():
            raise RuntimeError("the aggregation context unexpectedly contains the secret key")

    def average(self, updates: list[np.ndarray]):
        started = perf_counter()
        payloads = []
        for values in updates:
            chunks = [
                ts.ckks_vector(self.public_context, values[offset:offset + SLOTS].tolist())
                for offset in range(0, len(values), SLOTS)
            ]
            if any(len(chunk.ciphertext()) != 1 for chunk in chunks):
                raise RuntimeError("expected one ciphertext per packed chunk")
            payloads.append([chunk.serialize() for chunk in chunks])
        count_expected = math.ceil(len(updates[0]) / SLOTS)
        if any(len(client) != count_expected for client in payloads):
            raise RuntimeError("inconsistent number of ciphertexts across clients")

        # The server receives serialized ciphertexts and returns an encrypted sum.
        encrypted_sum = []
        for first, *others in zip(*payloads, strict=True):
            result = ts.ckks_vector_from(self.public_context, first)
            for payload in others:
                result += ts.ckks_vector_from(self.public_context, payload)
            encrypted_sum.append(result.serialize())
        decoded = [
            ts.ckks_vector_from(self.keyholder, payload).decrypt() for payload in encrypted_sum
        ]
        values = np.concatenate(decoded) / len(updates)
        elapsed = (perf_counter() - started) * 1000

        # The plaintext oracle is used locally only to audit the measured encrypted result.
        max_error = float(np.max(np.abs(values - np.mean(updates, axis=0))))
        if max_error > MAX_AVERAGE_ERROR:
            raise RuntimeError(f"CKKS average exceeds tolerance: {max_error:.3g}")
        return values, sum(len(payload) for client in payloads for payload in client), count_expected, elapsed, max_error


def run_trial(setting: Setting, rounds: int, datasets, test, order, crypto: EncryptedAverage):
    mask = np.sort(order[:setting.retained])
    weights = np.zeros((RANK, OUTPUTS))
    measurements = []
    for _ in range(rounds):
        local = [
            ((x.T @ (x @ weights - y)) / len(x)).ravel()[mask]
            for x, y in datasets
        ]
        update, uplink_bytes, count, elapsed, error = crypto.average(local)
        weights.ravel()[mask] -= LEARNING_RATE * update
        measurements.append((uplink_bytes, count, elapsed, error))

    test_x, test_y = test
    return {
        "configuration": setting.name,
        "retained_coordinates": setting.retained,
        "ciphertexts_per_client": measurements[0][1],
        "median_uplink_bytes": int(median(item[0] for item in measurements)),
        "median_ckks_round_ms": median(item[2] for item in measurements),
        "max_average_error": max(item[3] for item in measurements),
        "held_out_mse": float(np.mean((test_x @ weights - test_y)**2)),
    }


def run(rounds: int) -> dict:
    cryptos = {bits: EncryptedAverage(bits) for bits in (REFERENCE_CHAIN, SHORT_CHAIN)}
    # Warm both configurations before collecting round timings.
    for crypto in cryptos.values():
        crypto.average([np.zeros(NOMINAL_KEEP)] * CLIENTS)

    trials = []
    for index, seed in enumerate(SEEDS):
        datasets, test, order = synthetic_problem(seed)
        rotated = SETTINGS[index:] + SETTINGS[:index]
        for setting in rotated:
            result = run_trial(setting, rounds, datasets, test, order, cryptos[setting.chain])
            trials.append({"seed": seed, **result})

    baseline = {row["seed"]: row for row in trials if row["configuration"] == "baseline"}
    grouped = defaultdict(list)
    for row in trials:
        reference = baseline[row["seed"]]
        row["relative_mse_increase_percent"] = 100 * (row["held_out_mse"] / reference["held_out_mse"] - 1)
        row["uplink_reduction_percent"] = 100 * (1 - row["median_uplink_bytes"] / reference["median_uplink_bytes"])
        grouped[row["configuration"]].append(row)
    summary = {
        setting.name: {
            "ciphertexts_per_client": grouped[setting.name][0]["ciphertexts_per_client"],
            "median_uplink_bytes": median(row["median_uplink_bytes"] for row in grouped[setting.name]),
            "median_uplink_reduction_percent": median(row["uplink_reduction_percent"] for row in grouped[setting.name]),
            "median_ckks_round_ms": median(row["median_ckks_round_ms"] for row in grouped[setting.name]),
            "median_relative_mse_increase_percent": median(row["relative_mse_increase_percent"] for row in grouped[setting.name]),
            "worst_relative_mse_increase_percent": max(row["relative_mse_increase_percent"] for row in grouped[setting.name]),
            "max_average_error": max(row["max_average_error"] for row in grouped[setting.name]),
            "passes_mse_screen": all(row["relative_mse_increase_percent"] <= MSE_LIMIT_PERCENT for row in grouped[setting.name]),
        }
        for setting in SETTINGS
    }
    return {
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "tenseal": ts.__version__, "platform": platform.system()},
        "setup": {"clients": CLIENTS, "rounds_per_trial": rounds, "seeds": list(SEEDS),
                  "ring_degree": RING_DEGREE, "slots": SLOTS, "lookup_coordinates": RANK * OUTPUTS,
                  "max_average_error": MAX_AVERAGE_ERROR, "mse_limit_percent": MSE_LIMIT_PERCENT},
        "settings": [asdict(setting) for setting in SETTINGS],
        "summary": summary, "trials": trials,
    }


def artifacts(result: dict) -> dict[str, str]:
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=list(result["trials"][0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(result["trials"])
    setup = result["setup"]
    lines = [
        "# DictPFL-inspired CKKS pilot", "",
        f"Synthetic frozen-dictionary regression with {setup['clients']} clients, "
        f"{setup['rounds_per_trial']} rounds per trial and {len(setup['seeds'])} seeds. "
        "Clients send only encrypted active lookup gradients in a shared order. "
        "The server holds a public context and sums the serialized updates. "
        "Timings describe local CKKS processing including serialization and deserialization.", "",
        "| Setup | Active entries | Ciphertexts per client | Uplink bytes per round | Uplink change vs baseline | Held-out MSE change, median / worst | CKKS round ms |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for setting in result["settings"]:
        row = result["summary"][setting["name"]]
        lines.append(
            f"| {setting['name']} | {setting['retained']:,} | {row['ciphertexts_per_client']} | "
            f"{row['median_uplink_bytes']:,.0f} | {-row['median_uplink_reduction_percent']:+.2f}% | "
            f"{row['median_relative_mse_increase_percent']:+.2f}% / "
            f"{row['worst_relative_mse_increase_percent']:+.2f}% | {row['median_ckks_round_ms']:.2f} |"
        )
    worst_error = max(row["max_average_error"] for row in result["summary"].values())
    passing = [setting.name for setting in SETTINGS[1:] if result["summary"][setting.name]["passes_mse_screen"]]
    lines += [
        "", f"Largest absolute error against the plaintext average: **{worst_error:.3g}** "
        f"(limit **{MAX_AVERAGE_ERROR:.0e}**). The configurations meeting the predeclared "
        f"**{MSE_LIMIT_PERCENT:.0f}% relative MSE** screen for all seeds are "
        f"**{', '.join(passing) if passing else 'none'}**.", "",
        "The counts and byte sizes come from real TenSEAL CKKS operations. Uplink counts only the "
        "three client ciphertext payloads. Test MSE is for synthetic regression. The comparison uses "
        "static shared masks and addition-only aggregation, with aggregate decryption held by a "
        "separate local context. Full DictPFL training, adaptive pruning and key-distribution "
        "security require separate experiments.", "",
    ]
    return {"report.md": "\n".join(lines), "results.json": json_text(result), "trials.csv": output.getvalue()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=24)
    args = parser.parse_args()
    if args.rounds < 1 or args.output.exists():
        parser.error("use a positive round count and a fresh output directory")
    publish(args.output, artifacts(run(args.rounds)))
    print(args.output / "report.md")


if __name__ == "__main__":
    main()
