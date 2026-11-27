"""Staleness experiment: does the SNN beat lookup tables once the channel
estimate is old?

Needs ../data/dataset_d1.csv, dataset_d10.csv, dataset_d25.csv from
generate_staleness_datasets.m (same flights; gain estimate 20 / 200 / 500 ms old;
every controller also gets PM2.5 from 200 ms ago).

For each staleness level it runs, in results/d<k>/:
  sweep_asym.py (loss weight picked on validation, then final training),
  quantize.py (integer model + golden files), verify_golden.py, benchmark.py.
Then writes results/staleness_summary.{md,csv} and results/fig_staleness.pdf.

Usage:  python run_staleness.py            (about 5 minutes per level)
        python run_staleness.py --quick    (skip the sweep; uses asym 300)
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

HERE = Path(__file__).resolve().parent
RES = HERE.parent / "results"
DELAYS = [1, 10, 25]                     # samples of 20 ms
DT_MS = 20
SHOW = ["Model-based estimate (tuned margin)", "Model-based estimate, 4-bit input",
        "Lookup table, all 5 inputs (4-bit each)", "Hand-designed FLC (6 rules)",
        "MLP Q-network (5-64-64-11, FP32)", "ANFIS (32 rules, FP32)", "SNN integer (golden model)"]


def run(script, env, *args):
    print(f"    $ {script} {' '.join(args)}", flush=True)
    r = subprocess.run([sys.executable, script, *args], cwd=HERE, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-2000:], r.stderr[-3000:])
        raise SystemExit(f"{script} failed for {env['SNN_TAG']}")
    return r.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--rescore", action="store_true",
                    help="only rerun benchmark.py on the saved SNN predictions of each level")
    args = ap.parse_args()

    rows = []
    for k in DELAYS:
        tag = f"d{k}"
        env = dict(os.environ, SNN_DATASET=f"dataset_{tag}.csv", SNN_TAG=tag)
        if not (HERE.parent / "data" / env["SNN_DATASET"]).exists():
            raise SystemExit(f"missing data/{env['SNN_DATASET']} -- run generate_staleness_datasets.m first")
        print(f"\n=== gain estimate {k * DT_MS} ms old ({tag}) ===", flush=True)
        if args.rescore:
            run("benchmark.py", env)
            t = pd.read_csv(RES / tag / "benchmark_table.csv")
            t["gain_age_ms"] = k * DT_MS
            rows.append(t)
            continue
        if args.quick:
            out = run("train_snn.py", env, "--max_train", "0", "--max_val", "0")
            (RES / tag).mkdir(parents=True, exist_ok=True)
            (RES / tag / "train_log.txt").write_text(out)
        else:
            out = run("sweep_asym.py", env)
        print("\n".join("    " + l for l in out.splitlines() if l.startswith(("best asym", "VALIDATION"))))
        run("quantize.py", env)
        print("    " + run("verify_golden.py", env, str(RES / tag / "golden")).strip().splitlines()[-1])
        run("benchmark.py", env)
        t = pd.read_csv(RES / tag / "benchmark_table.csv")
        t["gain_age_ms"] = k * DT_MS
        rows.append(t)

    allt = pd.concat(rows, ignore_index=True)
    allt.to_csv(RES / "staleness_summary.csv", index=False)
    piv_e = allt.pivot(index="policy", columns="gain_age_ms", values="energy_%oracle")
    piv_o = allt.pivot(index="policy", columns="gain_age_ms", values="avoidable_outage_%")
    order = [p for p in SHOW if p in piv_e.index]
    with open(RES / "staleness_summary.md", "w") as f:
        f.write("Energy (% of oracle) / avoidable outage (%) on test flights, by age of the gain estimate\n\n")
        f.write("| Policy | " + " | ".join(f"{a} ms" for a in piv_e.columns) + " |\n")
        f.write("|---|" + "---|" * len(piv_e.columns) + "\n")
        for p in order:
            f.write(f"| {p} | " + " | ".join(f"{piv_e.loc[p, a]:.1f} / {piv_o.loc[p, a]:.2f}" for a in piv_e.columns) + " |\n")
    print("\n" + open(RES / "staleness_summary.md").read())

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4))
    for p in order:
        sub = allt[allt.policy == p].sort_values("gain_age_ms")
        style = dict(lw=2.4, marker="o") if p.startswith("SNN") else dict(lw=1.3, marker=".")
        a1.errorbar(sub.gain_age_ms, sub["energy_%oracle"], yerr=sub.energy_ci, capsize=3, label=p, **style)
        a2.errorbar(sub.gain_age_ms, sub["avoidable_outage_%"], yerr=sub.outage_ci, capsize=3, label=p, **style)
    a1.set_xlabel("Age of channel-gain estimate (ms)"); a1.set_ylabel("Harvested energy (% of oracle)"); a1.grid(alpha=.4)
    a2.set_xlabel("Age of channel-gain estimate (ms)"); a2.set_ylabel("Avoidable rate outage (%)"); a2.grid(alpha=.4)
    a1.legend(fontsize=7)
    fig.suptitle("Does the SNN beat lookup tables when the channel estimate is stale?")
    fig.tight_layout()
    fig.savefig(RES / "fig_staleness.pdf")
    print("saved results/fig_staleness.pdf")


if __name__ == "__main__":
    main()
