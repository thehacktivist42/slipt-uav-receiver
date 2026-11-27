"""v3 benchmark: choose rho 10 ms ahead under fast pointing-jitter fades.

Every policy sees only measurements up to 1 ms before the decision (received
power history, QPD spot offset); its rho takes effect H = 10 ms later and is
scored with the TRUE received power at that moment:
  * energy  = harvested energy as a % of the oracle on the same snapshot, counted
              only at instants where the policy meets the rate or no split could,
  * outage  = % of instants where the optical rate falls below R_min although the
              oracle could have met it (avoidable outage).
Mean +- 95 % CI across test snapshots. Every free parameter is tuned on TRAIN
(margins, regression weights) or VALIDATION (MLP loss weight) -- never on test.

The question this answers: once the decision must anticipate a fast fade, does
the SNN beat (a) acting on the last reading, (b) a 16-entry table, and
(c) linear / quadratic predictors and a same-size non-spiking MLP?
"""
import copy
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
import torch.nn as nn

from common import P, RESULTS, evaluate, flight_mean_ci, load_dataset, min_id_power, splits

LAMBDA = 5.0          # 1 % avoidable outage costs as much as 5 % energy
P_ID = min_id_power()
Z_MAX = 3.0
LAGS = [int(l) for l in np.atleast_1d(P["lags"])]


def dbm_to_w(x):
    return 1e-3 * 10 ** (np.asarray(x) / 10)


def rho_from_power(p_w, margin_db):
    """Closed-form rho* applied to a power estimate, backed off by margin_db."""
    need = P_ID * 10 ** (margin_db / 10)
    return np.where(p_w > need, 1 - need / np.maximum(p_w, 1e-30), 1.0)


def raw_features(df):
    """Same 7 quantities the SNN sees, at full precision."""
    cols = [df.p_l1.to_numpy()]
    cols += [df.p_l1.to_numpy() - df[f"p_l{l}"].to_numpy() for l in LAGS[1:]]
    cols += [df.qx.to_numpy(), df.qy.to_numpy()]
    return np.stack(cols, 1)


def poly2(X):
    n = X.shape[1]
    terms = [np.ones(len(X))] + [X[:, i] for i in range(n)]
    terms += [X[:, i] * X[:, j] for i in range(n) for j in range(i, n)]
    return np.stack(terms, 1)


def fit_ridge(A, y, lam=1e-3):
    return np.linalg.solve(A.T @ A + lam * np.eye(A.shape[1]), A.T @ y)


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


def tune_margin(df, pred_dbm):
    grid = np.linspace(0, 12, 49)
    us = [utility(df, rho_from_power(dbm_to_w(pred_dbm), m)) for m in grid]
    return grid[int(np.argmax(us))]


# ------------------------------------------------------------------ MLP baseline
def train_mlp(tr, va, h1=32, h2=16, epochs=12, seed=0):
    """Non-spiking network of the SNN's size, same target z = -log10(1-rho*) and
    the same asymmetric loss; the loss weight is picked on validation."""
    Ftr = raw_features(tr)
    mu, sd = Ftr.mean(0), Ftr.std(0) + 1e-9
    X = torch.tensor((Ftr - mu) / sd, dtype=torch.float32)
    z = torch.tensor(-np.log10(np.clip(1 - tr.rho_star.to_numpy(), 10 ** -Z_MAX, 1)), dtype=torch.float32)
    Xv = torch.tensor((raw_features(va) - mu) / sd, dtype=torch.float32)
    best = None
    for asym in (30, 100, 300, 1000):
        torch.manual_seed(seed)
        net = nn.Sequential(nn.Linear(X.shape[1], h1), nn.ReLU(), nn.Linear(h1, h2), nn.ReLU(), nn.Linear(h2, 1))
        opt = torch.optim.Adam(net.parameters(), lr=2e-3)
        for _ in range(epochs):
            perm = torch.randperm(len(X))
            for i in range(0, len(X), 2048):
                b = perm[i:i + 2048]
                err = net(X[b]).squeeze(-1) - z[b]
                loss = (torch.where(err > 0, float(asym), 1.0) * err ** 2).mean()
                opt.zero_grad(); loss.backward(); opt.step()
        with torch.no_grad():
            rho_v = 1 - 10 ** (-np.clip(net(Xv).squeeze(-1).numpy(), 0, Z_MAX))
        u = utility(va, rho_v)
        if best is None or u > best[0]:
            best = (u, asym, copy.deepcopy(net))
    _, asym, net = best

    def predict(df):
        with torch.no_grad():
            zz = net(torch.tensor((raw_features(df) - mu) / sd, dtype=torch.float32)).squeeze(-1).numpy()
        return 1 - 10 ** (-np.clip(zz, 0, Z_MAX))
    return predict, asym


# ------------------------------------------------------------------ main
def main():
    df = load_dataset()
    tr, va, te = splits(df)
    trs = tr.sample(n=min(120000, len(tr)), random_state=1)
    y_tr = 10 * np.log10(trs.Pr_opt.to_numpy() / 1e-3)            # target: power at n + H (dBm)

    print("fitting / tuning on TRAIN (and VALIDATION for the MLP) ...")
    m_last = tune_margin(trs, trs.p_l1.to_numpy())
    lo, hi = P["norm"]["p_dBm"]
    p4 = lambda d: hi - d.s_p1.to_numpy() / P["T_max"] * (hi - lo)   # 4-bit reading the SNN sees
    m_lut = tune_margin(trs, p4(trs))
    w_lin = fit_ridge(np.c_[np.ones(len(trs)), raw_features(trs)], y_tr)
    pred_lin = lambda d: np.c_[np.ones(len(d)), raw_features(d)] @ w_lin
    m_lin = tune_margin(trs, pred_lin(trs))
    w_q = fit_ridge(poly2(raw_features(trs)), y_tr)
    pred_q = lambda d: poly2(raw_features(d)) @ w_q
    m_q = tune_margin(trs, pred_q(trs))
    mlp, mlp_asym = train_mlp(tr.sample(n=min(150000, len(tr)), random_state=2), va)
    y_te = 10 * np.log10(te.Pr_opt.to_numpy() / 1e-3)
    rmse_pred = {name: float(np.sqrt(np.mean((f(te) - y_te) ** 2)))
                 for name, f in (("last reading", lambda d: d.p_l1.to_numpy()), ("linear", pred_lin),
                                 ("quadratic", pred_q))}
    print(f"  margins (dB): last {m_last:.2f} | 4-bit LUT {m_lut:.2f} | linear {m_lin:.2f} | quadratic {m_q:.2f}; "
          f"MLP asym {mlp_asym}")

    n_q = poly2(raw_features(te.iloc[:2])).shape[1]
    q_name = f"Quadratic predictor ({n_q} terms)"
    pols = {
        "Oracle rho* (true power at n+H)": te.rho_star.to_numpy(),
        "Last reading, full precision": rho_from_power(dbm_to_w(te.p_l1), m_last),
        "Last reading, 4-bit (16-entry LUT)": rho_from_power(dbm_to_w(p4(te)), m_lut),
        "Linear predictor (8 terms)": rho_from_power(dbm_to_w(pred_lin(te)), m_lin),
        q_name: rho_from_power(dbm_to_w(pred_q(te)), m_q),
        "MLP 7-32-16-1 (FP32)": mlp(te),
    }
    for name, f in (("SNN float32", "pred_snn_float.npy"), ("SNN integer (golden model)", "pred_snn_int.npy")):
        if (RESULTS / f).exists():
            pols[name] = np.load(RESULTS / f)
        else:
            print(f"  (no results/{f}: run train_snn.py and quantize.py first)")

    snn_ops = json.load(open(RESULTS / "snn_ops.json")) if (RESULTS / "snn_ops.json").exists() else None
    ops = {
        "Last reading, full precision": "dB-to-W LUT + 1 div + 1 compare",
        "Last reading, 4-bit (16-entry LUT)": "1 table read",
        "Linear predictor (8 terms)": "8 MACs + dB-to-W LUT + 1 div",
        q_name: f"{n_q + 28} MACs + dB-to-W LUT + 1 div",
        "MLP 7-32-16-1 (FP32)": "752 FP32 MACs + 48 ReLU + 1 exp",
    }
    if snn_ops:
        cfg = snn_ops["config"]
        ops["SNN integer (golden model)"] = (
            f"{snn_ops['synaptic_adds']['mean']:.0f} event adds (max {snn_ops['synaptic_adds']['max']}), "
            f"{snn_ops['leak_shift_subs']['mean']:.0f} shift-subs, {snn_ops['threshold_compares']['mean']:.0f} "
            f"compares, 1 LUT; {cfg[1]}-bit weights, {cfg[2]}-bit membranes")

    rows = []
    for name, rho in pols.items():
        pf = per_flight(te, rho)
        e, ec = flight_mean_ci(100 * pf.energy)
        a, ac = flight_mean_ci(100 * pf.avoid)
        rows.append({"policy": name, "energy_%oracle": e, "energy_ci": ec, "avoidable_outage_%": a,
                     "outage_ci": ac, "ops_per_inference": ops.get(name, "")})
    unavoid = 100 * per_flight(te, te.rho_star.to_numpy()).unavoid.mean()
    pd.DataFrame(rows).to_csv(RESULTS / "benchmark_v3.csv", index=False)
    with open(RESULTS / "benchmark_v3.md", "w") as f:
        f.write(f"Test snapshots: {te.flight.nunique()} | decision horizon {P['horizon']} ms | "
                f"unavoidable outage {unavoid:.2f} %\n\n")
        f.write("10 ms-ahead received-power prediction RMSE (dB): " +
                ", ".join(f"{k} {v:.2f}" for k, v in rmse_pred.items()) + "\n\n")
        f.write("| Policy | Energy (% of oracle) | Avoidable outage (%) | Ops / inference |\n|---|---|---|---|\n")
        for r in rows:
            f.write(f"| {r['policy']} | {r['energy_%oracle']:.2f} +- {r['energy_ci']:.2f} | "
                    f"{r['avoidable_outage_%']:.2f} +- {r['outage_ci']:.2f} | {r['ops_per_inference']} |\n")
    print(open(RESULTS / "benchmark_v3.md").read())

    # Figure: one test snapshot with deep fades + bars
    fl = te.groupby("flight").rho_star.std().idxmax()
    m = (te.flight == fl).to_numpy()
    fig = plt.figure(figsize=(11, 7))
    ax = fig.add_subplot(2, 1, 1)
    for name in [n for n in pols if n.startswith(("Oracle", "Last reading, 4", "Quadratic", "SNN integer"))]:
        style = dict(lw=2.0, color="k", ls="--") if name.startswith("Oracle") else dict(lw=1.1)
        ax.plot(te.t[m], pols[name][m], label=name, **style)
    ax.set_xlabel("Time (s)"); ax.set_ylabel(r"$\rho$ (applied 10 ms later)"); ax.grid(alpha=.4)
    ax.set_title(f"Test snapshot {fl}: pointing-jitter fades"); ax.legend(fontsize=7, loc="lower left")
    names = [r["policy"].split(" (")[0].replace("Last reading, ", "Last, ") for r in rows]
    for k, (key, ci, lab) in enumerate((("energy_%oracle", "energy_ci", "Harvested energy (% of oracle)"),
                                         ("avoidable_outage_%", "outage_ci", "Avoidable rate outage (%)"))):
        a = fig.add_subplot(2, 2, 3 + k)
        a.bar(range(len(rows)), [r[key] for r in rows], yerr=[r[ci] for r in rows], capsize=3)
        a.set_xticks(range(len(rows))); a.set_xticklabels(names, rotation=40, ha="right", fontsize=7)
        a.set_ylabel(lab); a.grid(axis="y", alpha=.4)
    fig.tight_layout()
    fig.savefig(RESULTS / "fig_benchmark_v3.pdf")
    print("saved results/fig_benchmark_v3.pdf")


if __name__ == "__main__":
    main()
