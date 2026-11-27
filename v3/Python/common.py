"""Shared helpers: parameters, dataset loading, physics mirror, TTFS spikes.

Everything physical is read from ../data/params.json, which params_v2.m writes,
so MATLAB and Python always use the same numbers.
"""
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import torch

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"


def load_params():
    with open(DATA / "params.json") as f:
        return json.load(f)


P = load_params()

# Which dataset / results folder to use. Defaults = the main pipeline.
# run_staleness.py sets these, e.g. SNN_DATASET=dataset_d10.csv SNN_TAG=d10
DATASET = os.environ.get("SNN_DATASET", "dataset_v3.csv")
TAG = os.environ.get("SNN_TAG", "")
RESULTS = HERE.parent / "results" / TAG if TAG else HERE.parent / "results"
RESULTS.mkdir(parents=True, exist_ok=True)
ANFIS_PRED = DATA / (f"anfis_test_pred_{TAG}.csv" if TAG else "anfis_test_pred.csv")

# TTFS latency columns (0..T_max), listed in params.json by params_v3.m:
# power 1 ms ago, its change over 2/4/8/16 ms, QPD spot offset x and y.
FEATURES = list(P["features"]) if "features" in P else []
K_B = 1.380649e-23
Q_E = 1.602176634e-19


T_MAX = int(P["T_max"])
N_TICKS = T_MAX + 1 + int(P["n_extra_ticks"])  # ticks simulated per inference


def load_dataset():
    df = pd.read_csv(DATA / DATASET)
    missing = [f for f in FEATURES if f not in df.columns]
    if missing:
        raise SystemExit(f"{DATASET} has no {missing}: run generate_dataset_v3 in MATLAB first")
    df["flight"] = df["flight"].astype(int)
    df["split"] = df["split"].astype(int)
    return df


def splits(df):
    return df[df.split == 0], df[df.split == 1], df[df.split == 2]


# ---------------------------------------------------------------- physics
def optical_rate(p_id):
    """Optical data rate (bit/s) for photodiode power p_id (W). Mirrors optical_rate.m."""
    i_ph = P["resp"] * p_id
    sig = (P["mod_index"] * i_ph) ** 2 / 2
    noise = 2 * Q_E * i_ph * P["B_opt"] + 4 * K_B * P["T_kelvin"] * P["B_opt"] / P["R_load"]
    return P["B_opt"] * np.log2(1 + sig / noise)


def harvested(rho, pr_opt):
    """PV harvested power (W) for split rho. Mirrors evaluate_allocation.m."""
    i_dc = P["pv_resp"] * rho * pr_opt
    return P["pv_F"] * i_dc * P["pv_Vt"] * np.log1p(i_dc / P["pv_I0"])


def min_id_power():
    """Closed-form photodiode power for R_min. Mirrors min_id_power.m."""
    S = 2 ** (P["R_min"] / P["B_opt"]) - 1
    n_th = 4 * K_B * P["T_kelvin"] * P["B_opt"] / P["R_load"]
    a = (P["mod_index"] * P["resp"]) ** 2 / 2
    b = S * 2 * Q_E * P["resp"] * P["B_opt"]
    c = S * n_th
    return (b + np.sqrt(b * b + 4 * a * c)) / (2 * a)


def evaluate(rho, pr_opt):
    """Harvested power and whether the optical rate requirement is met."""
    rho = np.clip(rho, 0.0, 1.0)
    p = harvested(rho, pr_opt)
    ok = optical_rate((1 - rho) * pr_opt) >= P["R_min"] * (1 - 1e-6)
    return p, ok


# ---------------------------------------------------------------- spikes
def ttfs_spikes(latencies):
    """latencies: (B, F) ints in 0..T_MAX  ->  spikes (N_TICKS, B, F) float, one spike each."""
    lat = torch.as_tensor(np.asarray(latencies), dtype=torch.long)
    ticks = torch.arange(N_TICKS).view(-1, 1, 1)
    return (ticks == lat.unsqueeze(0)).float()


def flight_mean_ci(values_by_flight):
    v = np.asarray(values_by_flight, dtype=float)
    m = v.mean()
    ci = 1.96 * v.std(ddof=1) / np.sqrt(len(v)) if len(v) > 1 else 0.0
    return m, ci
