# SPDX-License-Identifier: Apache-2.0
"""Offline RC2 example. Read a release ZIP or a pair of local lookup logs. Never run a model."""

import argparse
import csv
from decimal import Decimal
import hashlib
import io
import json
import math
from pathlib import Path
import zipfile

ZIP_NAME = "Qwen4Local-20261219-rc2-repro-v6.zip"
SHA256 = "f9cbba199036401082a82d436500ec3ddd9cc718f395d09173ee6cba805310e6"
TASKS = ["walk", "plan", "key", "math", "story"]
PAIRS = [("3", "s3_base_c", "s3_320_c"), ("4", "b4r_1152_c", "b4r_320_c")]
PREFIX = "RC2: 90 files OK. 14 historical route records. No model started by this check."


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def limited_read(path, limit):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, f"{path.name} exceeds the expected file size")
    return data


def saving(a, b):
    return (a - b) * 100 / a


def check_history(path):
    data = limited_read(path, 1_000_000)
    require(hashlib.sha256(data).hexdigest() == SHA256, "Wrong ZIP. Use the original RC2 asset, not Source code.")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        require(len(z.namelist()) == len(set(z.namelist())) == 106, "ZIP entry count")
        require(z.testzip() is None, "ZIP CRC error")
        rows = list(csv.DictReader(io.StringIO(
            z.read("Qwen4Local-RC2/results/matched.csv").decode("utf-8-sig"), newline="")))
        records = json.loads(z.read("reproduce/paired-requests.json").decode("utf-8-sig"),
                             parse_float=Decimal)

    print("Release ZIP SHA-256 and CRC OK (106 files). Historical engine timings only.")
    for mode, before, after in PAIRS:
        row, = [r for r in rows if (r["mode"], r["control"], r["trial"]) == (mode, before, after)]
        require((row["lookup_tokens"], row["requests"], row["valid"]) == ("102030", "5", "True"),
                "Incorrect historical group")
        totals, first = [], []
        for name, side in [(before, "control"), (after, "trial")]:
            items = records[name]
            require([r["key"] for r in items] == TASKS and all(r["ok"] is True for r in items), name)
            require(items[2]["prompt"] == 102030, "Wrong lookup input length")
            total = sum(r["seconds"] for r in items)
            require(abs(total - Decimal(row[side + "_elapsed_s"])) <= Decimal("0.003"), name)
            require(items[2]["ttft"] == Decimal(row[side + "_lookup_ttft_s"]), "First token mismatch")
            totals.append(total)
            first.append(items[2]["ttft"])
        pct = saving(*totals)
        require(f"{pct:.2f}" == row["time_saved_pct"], "Percentage mismatch")
        print(f"Mode {mode} | 5 requests {totals[0]:.3f} -> {totals[1]:.3f} s | saved {pct:.2f}%"
              f" | key first token {first[0]:.3f} -> {first[1]:.3f} s")

    cover, = [r for r in rows if (r["control"], r["trial"]) == ("s3_base_d", "s3_320_d")]
    require((cover["valid"], cover["requests"], cover["lookup_tokens"]) == ("True", "7", "20430"),
            "Wrong cover group")
    a, b = Decimal(cover["control_elapsed_s"]), Decimal(cover["trial_elapsed_s"])
    pct = saving(a, b)
    require(f"{pct:.2f}" == cover["time_saved_pct"], "Cover timing mismatch")
    print(f"Separate mode 3 cover | 7 requests {a} -> {b} s | saved {pct:.2f}%"
          f" | {cover['control_tps']} -> {cover['trial_tps']} tok/s")


def unique_fields(pairs):
    require(len({k for k, _ in pairs}) == len(pairs), "Duplicate JSON field")
    return dict(pairs)


def read_log(path, reserve):
    raw = limited_read(path, 1_000_000)
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    lines = [s.strip() for s in raw.decode(encoding).splitlines() if s.strip()]
    require(len(lines) == 7 and lines[0] == PREFIX, "Expected one complete replay.py lookup stdout per file")
    rows = [json.loads(s, object_pairs_hook=unique_fields) for s in lines[1:]]
    for name, row in zip(["warm"] + TASKS, rows, strict=True):
        require(isinstance(row, dict) and row["question"] == name, f"Missing or out of order: {name}")
        route = (row["mode"], row["key"], row["window"], row["workers"], row["reserve_mib"])
        require(route == ("4", "4_ext_basalt", 131072, 11, reserve), f"Unexpected route at {name}")
        for field in ["input_tokens", "output_tokens"]:
            require(type(row[field]) is int and row[field] > 0, f"{name}: invalid {field}")
        for field in ["generation_s", "first_s", "client_s"]:
            value = row[field]
            require(type(value) in (int, float) and math.isfinite(value) and value > 0,
                    f"{name}: invalid {field}")
        require(row["first_s"] <= row["generation_s"], f"{name}: inconsistent timing")
        require(row["reuse"] is (name != "warm"), f"{name}: unexpected model reload or warm start")
        require(row["cached"] is None or
                (type(row["cached"]) is int and 0 <= row["cached"] <= row["input_tokens"]),
                f"{name}: invalid cached token count")
        if name in ("walk", "plan", "story"):
            require(row["output_tokens"] == 512, f"{name}: need all 512 output tokens")
        if name in ("key", "math"):
            require(row["exact"] is True, f"{name}: incorrect answer")
        if name == "key":
            require(row["input_tokens"] == 102030 and row["same_prompt_length"] is True,
                    "Expected 102030 key input tokens")
    return rows


def compare(path_a, path_b):
    a, b = read_log(path_a, 1152), read_log(path_b, 320)
    for left, right in zip(a, b, strict=True):
        for field in ("input_tokens", "output_tokens", "reuse", "cached", "finish"):
            require(left[field] == right[field], f"{left['question']}: different {field}, no paired result")
    totals = [sum(Decimal(str(r["generation_s"])) for r in rows[1:]) for rows in (a, b)]
    print("Local mode 4 gateway only. A 1152 MiB -> B 320 MiB. Excludes warmup.")
    print(f"5 requests {totals[0]:.3f} -> {totals[1]:.3f} s | saved {saving(*totals):.2f}%"
          f" | key first token {a[3]['first_s']:.3f} -> {b[3]['first_s']:.3f} s")
    print("Check hardware, software and hardware load separately. Answer quality is not scored.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--zip", type=Path, help="Original release ZIP. Defaults to the current directory.")
    group.add_argument("--compare", type=Path, nargs=2, metavar=("A", "B"),
                       help="Two successful mode 4 lookup stdout files, standard then dedicated")
    args = parser.parse_args()
    try:
        if args.compare:
            compare(*args.compare)
        else:
            check_history(args.zip or Path(ZIP_NAME))
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError, zipfile.BadZipFile) as exc:
        parser.error(f"Cannot verify: {exc}")


if __name__ == "__main__":
    main()
