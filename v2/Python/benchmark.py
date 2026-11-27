"""Week 7 redone: every policy is run on the held-out TEST flights.

Each policy sees only what the UAV can measure at that instant (noisy local
PM2.5 and RH, GPS distance, previous-sample optical-gain estimate) and outputs
rho. It is then scored with the TRUE received power:
  * energy  = harvested energy as a % of the oracle (rho*) on the same flight,
  * outage  = % of samples where the optical rate falls below R_min although the
              oracle could have met it ("avoidable" outage; unavoidable ones,
              where even rho* cannot meet R_min, are reported separately).
Mean +- 95 % confidence interval across test flights.

Baselines that have free parameters are tuned on TRAIN flights with the same
utility U = energy_ratio - LAMBDA * avoidable_outage. Nothing is tuned on test.
"""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
import torch.nn as nn

from common import (ANFIS_PRED, FEATURES, P, RESULTS, evaluate, flight_mean_ci, load_dataset,
                    min_id_power, splits)

LAMBDA = 5.0          # 1 % avoidable outage costs as much as 5 % energy
P_ID = min_id_power()
P_TX = P["P_opt_tx"]


# ------------------------------------------------------------------ policies
def pr_hat(df):
    """Received-power estimate from the previous-sample gain measurement."""
    return 10 ** (df.gopt_db_meas.to_numpy() / 10) * P_TX


def pol_estimate(df, margin_db):
    """Model-based: closed-form rho* applied to the (noisy, one-sample-old) estimate."""
    need = P_ID * 10 ** (margin_db / 10)
    pr = pr_hat(df)
    return np.where(pr > need, 1 - need / pr, 1.0)


def pol_estimate_4bit(df, margin_db):
    """Same rule, but fed the 4-bit TTFS-quantised gain the SNN sees (fair input precision)."""
    lo, hi = P["norm"]["gopt_dB"]
    g = hi - df.s_gopt.to_numpy() / P["T_max"] * (hi - lo)      # invert t = round(T(1-X))
    need = P_ID * 10 ** (margin_db / 10)
    pr = 10 ** (g / 10) * P_TX
    return np.where(pr > need, 1 - need / pr, 1.0)


def pol_constant(df, rho):
    return np.full(len(df), rho)


def pol_cutoff(df, thr_log_pm, rho_hi, rho_lo):
    return np.where(np.log10(np.maximum(df.pm_meas.to_numpy(), 1)) < thr_log_pm, rho_hi, rho_lo)


def _tri(x, a, b, c):
    return np.clip(np.minimum((x - a) / (b - a + 1e-12), (c - x) / (c - b + 1e-12)), 0, 1)


def pol_flc(df):
    """Hand-designed zero-order Sugeno FLC (not tuned): 3 gain MFs x 2 PM MFs = 6 rules."""
    g = df.gopt_db_meas.to_numpy()
    pm = np.log10(np.maximum(df.pm_meas.to_numpy(), 1))
    weak = np.clip((-38 - g) / 12, 0, 1)                  # shoulder, full below -50 dB
    med = _tri(g, -50, -38, -26)
    strong = np.clip((g + 38) / 12, 0, 1)                 # shoulder, full above -26 dB
    clean = np.clip((3.0 - pm) / 0.8, 0, 1)
    smoky = 1 - clean
    rules = [(strong * clean, 0.99), (strong * smoky, 0.97), (med * clean, 0.95),
             (med * smoky, 0.90), (weak * clean, 0.70), (weak * smoky, 0.50)]
    num = sum(w * c for w, c in rules)
    den = sum(w for w, _ in rules) + 1e-12
    return num / den


QNET_ACTIONS = np.array([0, .2, .4, .6, .7, .8, .85, .9, .95, .98, 1.0])


def qnet_inputs(df):
    nz = lambda x, r: np.clip((x - r[0]) / (r[1] - r[0]), 0, 1)
    n = P["norm"]
    return np.stack([nz(np.log10(np.maximum(df.pm_meas, 1)), n["pm_log10"]), nz(df.rh_meas, n["rh"]),
                     nz(df.d, n["dist"]), nz(df.gopt_db_meas, n["gopt_dB"]),
                     nz(np.log10(np.maximum(df.pm_meas_hist, 1)), n["pm_log10"])], 1).astype(np.float32)


def train_qnet(tr, seed=0, epochs=15):
    """5-64-64-11 MLP Q-network. rho does not change the next state here, so this is
    a contextual bandit (gamma = 0); with full reward information for all 11 actions
    from the simulator we regress Q(s, a) = r(s, a) directly."""
    torch.manual_seed(seed)
    X = torch.tensor(qnet_inputs(tr))
    pr = tr.Pr_opt.to_numpy()
    feas = tr.feasible.to_numpy() > 0.5
    R = np.zeros((len(tr), len(QNET_ACTIONS)), np.float32)
    for j, a in enumerate(QNET_ACTIONS):
        p, ok = evaluate(np.full(len(tr), a), pr)
        # reward = share of this sample's optimum harvest, minus the outage penalty
        R[:, j] = p / np.maximum(tr.P_star.to_numpy(), 1e-12) - LAMBDA * (~ok & feas)
    R = torch.tensor(R)
    net = nn.Sequential(nn.Linear(len(FEATURES), 64), nn.ReLU(), nn.Linear(64, 64), nn.ReLU(), nn.Linear(64, len(QNET_ACTIONS)))
    opt = torch.optim.Adam(net.parameters(), lr=1e-3)
    for ep in range(epochs):
        perm = torch.randperm(len(X))
        for i in range(0, len(X), 2048):
            b = perm[i:i + 2048]
            loss = ((net(X[b]) - R[b]) ** 2).mean()
            opt.zero_grad(); loss.backward(); opt.step()
    return net


def pol_qnet(df, net):
    with torch.no_grad():
        q = net(torch.tensor(qnet_inputs(df))).numpy()
    return QNET_ACTIONS[q.argmax(1)]


# Data-driven lookup table over the SAME 4-bit TTFS inputs the SNN sees.
# Full key = all 5 latencies (16^5 = 1,048,576 addresses, 1 byte each); cells with
# too few training samples fall back to coarser keys. Each cell stores a low
# quantile of rho* among its training samples (safety against overshoot); the
# quantile is chosen on VALIDATION flights.
TABLE_LEVELS = [FEATURES, ["s_gopt", "s_pm", "s_pmh"], ["s_gopt", "s_pmh"], ["s_gopt"]]


def build_table(tr, q, min_n=20):
    levels = []
    for keys in TABLE_LEVELS:
        g = tr.groupby(keys).rho_star
        cnt = g.size()
        levels.append((keys, g.quantile(q)[cnt >= min_n]))
    return levels, float(tr.rho_star.quantile(q))


def pol_table(df, table):
    levels, glob = table
    out = np.full(len(df), np.nan)
    for keys, ser in levels:
        idx = pd.MultiIndex.from_frame(df[keys]) if len(keys) > 1 else pd.Index(df[keys[0]])
        vals = ser.reindex(idx).to_numpy()
        fill = np.isnan(out) & ~np.isnan(vals)
        out[fill] = vals[fill]
    out[np.isnan(out)] = glob
    return out


# ------------------------------------------------------------------ scoring
def per_flight(df, rho):
    p, ok = evaluate(rho, df.Pr_opt.to_numpy())
    feas = df.feasible.to_numpy() > 0.5
    # Energy is credited only where the policy meets the rate or no split could
    # (26 Nov 2026). Otherwise a policy could harvest "more than the optimum" by
    # giving up the data link, since the optimum is constrained and it is not.
    p = np.where(ok | ~feas, p, 0.0)
    out = pd.DataFrame({"flight": df.flight.to_numpy(), "p": p, "pstar": df.P_star.to_numpy(),
                        "avoid": (~ok & feas).astype(float), "unavoid": (~feas).astype(float)})
    g = out.groupby("flight")
    return pd.DataFrame({"energy": g.p.sum() / g.pstar.sum(), "avoid": g.avoid.mean(), "unavoid": g.unavoid.mean()})


def utility(df, rho):
    pf = per_flight(df, rho)
    return pf.energy.mean() - LAMBDA * pf.avoid.mean()


def tune(tr, fn, grid):
    best, arg = -1e9, None
    for params in grid:
        u = utility(tr, fn(tr, *params))
        if u > best:
            best, arg = u, params
    return arg


# ------------------------------------------------------------------ main
def main():
    df = load_dataset()
    tr, va, te = splits(df)
    trs = tr.sample(n=min(80000, len(tr)), random_state=1)     # tuning subset (speed)

    print("tuning baselines on TRAIN flights ...")
    c_rho = tune(trs, pol_constant, [(r,) for r in np.linspace(0.5, 1.0, 51)])
    cut = tune(trs, pol_cutoff, [(t, hi, lo) for t in np.linspace(2.0, 3.6, 17)
                                 for hi in (0.9, 0.95, 0.98, 0.99) for lo in (0.3, 0.5, 0.7, 0.8, 0.9)])
    margin = tune(trs, pol_estimate, [(m,) for m in np.linspace(0, 10, 41)])
    margin4 = tune(trs, pol_estimate_4bit, [(m,) for m in np.linspace(0, 10, 41)])
    print(f"  constant rho = {c_rho[0]:.2f} | cutoff log10PM < {cut[0]:.2f}: {cut[1]} else {cut[2]} | "
          f"estimate margin = {margin[0]:.2f} dB (4-bit input: {margin4[0]:.2f} dB)")
    net = train_qnet(trs)
    best = None
    for q in (0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5):            # quantile chosen on validation
        tab_q = build_table(tr, q)
        u = utility(va, pol_table(va, tab_q))
        if best is None or u > best[0]:
            best = (u, q, tab_q)
    _, q_tab, table = best
    n_cells = len(table[0][0][1])
    print(f"  lookup table: quantile {q_tab}, {n_cells} filled full-key cells")

    pols = {
        "Oracle rho* (perfect, current info)": te.rho_star.to_numpy(),
        "Constant rho (tuned)": pol_constant(te, *c_rho),
        "Static PM2.5 cutoff (tuned)": pol_cutoff(te, *cut),
        "Hand-designed FLC (6 rules)": pol_flc(te),
        "Model-based estimate (tuned margin)": pol_estimate(te, *margin),
        "Model-based estimate, 4-bit input": pol_estimate_4bit(te, *margin4),
        "Lookup table, all 5 inputs (4-bit each)": pol_table(te, table),
        "MLP Q-network (5-64-64-11, FP32)": pol_qnet(te, net),
    }
    if ANFIS_PRED.exists():
        a = np.clip(pd.read_csv(ANFIS_PRED, header=None).to_numpy().ravel(), 0, 1)
        if len(a) == len(te):
            pols["ANFIS (32 rules, FP32)"] = a
        else:
            print(f"  ({ANFIS_PRED.name} has {len(a)} rows, test set has {len(te)}: stale file, skipped)")
    else:
        print(f"  (no data/{ANFIS_PRED.name} yet -- run the MATLAB ANFIS script to add the ANFIS row)")
    for name, f in (("SNN float32", "pred_snn_float.npy"), ("SNN integer (golden model)", "pred_snn_int.npy")):
        if (RESULTS / f).exists():
            pols[name] = np.load(RESULTS / f)

    snn_ops = json.load(open(RESULTS / "snn_ops.json")) if (RESULTS / "snn_ops.json").exists() else None
    ops = {
        "Oracle rho* (perfect, current info)": "n/a (needs true current channel)",
        "Constant rho (tuned)": "0",
        "Static PM2.5 cutoff (tuned)": "1 compare",
        "Hand-designed FLC (6 rules)": "~40 FP32 ops + 1 div",
        "Model-based estimate (tuned margin)": "1 dB-to-linear LUT + 1 div + 1 compare",
        "Model-based estimate, 4-bit input": "16-entry LUT (no arithmetic)",
        "Lookup table, all 5 inputs (4-bit each)": f"1 table read ({n_cells} filled cells + fallbacks; 1 MiB if stored flat)",
        "MLP Q-network (5-64-64-11, FP32)": "5,120 FP32 MACs + 139 ReLU/argmax",
        "ANFIS (32 rules, FP32)": "10 exp + ~250 FP32 ops + 1 div",
    }
    if snn_ops:
        cfg = snn_ops["config"]
        txt = (f"{snn_ops['synaptic_adds']['mean']:.0f} event-driven adds (max {snn_ops['synaptic_adds']['max']}), "
               f"{snn_ops['leak_shift_subs']['mean']:.0f} shift-subs, {snn_ops['threshold_compares']['mean']:.0f} compares, "
               f"1 LUT; {cfg[1]}-bit weights, {cfg[2]}-bit membranes")
        ops["SNN integer (golden model)"] = txt
        ops["SNN float32"] = "same event structure, FP32"

    rows = []
    for name, rho in pols.items():
        pf = per_flight(te, rho)
        e, ec = flight_mean_ci(100 * pf.energy)
        a, ac = flight_mean_ci(100 * pf.avoid)
        rmse = np.sqrt(np.mean((rho - te.rho_star.to_numpy()) ** 2))
        rows.append({"policy": name, "energy_%oracle": e, "energy_ci": ec, "avoidable_outage_%": a,
                     "outage_ci": ac, "rmse_vs_rho*": rmse, "ops_per_inference": ops.get(name, "")})
    unavoid = 100 * per_flight(te, te.rho_star.to_numpy()).unavoid.mean()
    tab = pd.DataFrame(rows)
    tab.to_csv(RESULTS / "benchmark_table.csv", index=False)

    with open(RESULTS / "benchmark_table.md", "w") as f:
        f.write(f"Test flights: {te.flight.nunique()} | unavoidable optical outage (even rho* fails): {unavoid:.2f} %\n\n")
        f.write("| Policy | Energy (% of oracle) | Avoidable outage (%) | RMSE vs rho* | Ops / inference |\n|---|---|---|---|---|\n")
        for r in rows:
            f.write(f"| {r['policy']} | {r['energy_%oracle']:.2f} +- {r['energy_ci']:.2f} | "
                    f"{r['avoidable_outage_%']:.2f} +- {r['outage_ci']:.2f} | {r['rmse_vs_rho*']:.4f} | {r['ops_per_inference']} |\n")
    with open(RESULTS / "benchmark_table.tex", "w") as f:
        f.write("\\begin{tabular}{lccc}\n\\toprule\nPolicy & Energy (\\% of oracle) & Avoidable outage (\\%) & RMSE \\\\\n\\midrule\n")
        for r in rows:
            f.write(f"{r['policy'].replace('%', '\\%')} & {r['energy_%oracle']:.1f} $\\pm$ {r['energy_ci']:.1f} & "
                    f"{r['avoidable_outage_%']:.2f} $\\pm$ {r['outage_ci']:.2f} & {r['rmse_vs_rho*']:.3f} \\\\\n")
        f.write("\\bottomrule\n\\end{tabular}\n")
    print(open(RESULTS / "benchmark_table.md").read())

    # Figure (replaces Fig. 7): one test flight + bars with 95 % CIs
    g = te.groupby("flight")
    cand = g.rho_star.std()[g.feasible.mean() > 0.6]
    fl = cand.idxmax()                                         # most dynamic, mostly-feasible test flight
    m = (te.flight == fl).to_numpy()
    fig = plt.figure(figsize=(11, 7))
    ax = fig.add_subplot(2, 1, 1)
    shown = [n for n in pols if n.startswith(("Oracle", "Lookup", "Model-based estimate, 4", "SNN integer", "ANFIS"))]
    for name in shown:
        style = dict(lw=2.2, color="k", ls="--") if name.startswith("Oracle") else dict(lw=1.1)
        ax.plot(te.t[m], pols[name][m], label=name, **style)
    ax.set_xlabel("Time (s)"); ax.set_ylabel(r"$\rho$"); ax.set_ylim(-0.02, 1.05); ax.grid(alpha=.4)
    ax.set_title(f"Test flight {fl}: PV/photodiode split chosen by each policy")
    ax.legend(fontsize=7, ncol=2, loc="lower left")
    names = [r["policy"].split(" (")[0] for r in rows]
    for k, (key, ci, lab) in enumerate((("energy_%oracle", "energy_ci", "Harvested energy (% of oracle)"),
                                         ("avoidable_outage_%", "outage_ci", "Avoidable rate outage (%)"))):
        a = fig.add_subplot(2, 2, 3 + k)
        a.bar(range(len(rows)), [r[key] for r in rows], yerr=[r[ci] for r in rows], capsize=3)
        a.set_xticks(range(len(rows))); a.set_xticklabels(names, rotation=40, ha="right", fontsize=7)
        a.set_ylabel(lab); a.grid(axis="y", alpha=.4)
    fig.tight_layout()
    fig.savefig(RESULTS / "fig7_benchmark.pdf")
    print("saved results/fig7_benchmark.pdf")


if __name__ == "__main__":
    main()
