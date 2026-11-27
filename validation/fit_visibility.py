"""fit_visibility.py -- fit and validate the smog extinction model on Delhi data.

Model (paper eq. 1, dry Q):
    b_ext = 1e-3 * Q * (1 - RH)^(-g) * PM2.5 + b_R          [km^-1]
    Q in m^2/g, PM2.5 in ug/m^3, b_R = Rayleigh scattering at 550 nm.
Linearised for fitting:
    y = ln[(b_obs - b_R) / (1e-3 * PM2.5)] = ln Q + g * x,   x = -ln(1 - RH)
so a straight-line fit gives slope g and intercept ln Q (Q is the dry value,
because (1 - RH)^(-g) = 1 at RH = 0).

Data: VIDP METAR (visibility, T, Td) + CPCB hourly PM2.5 at IGI Airport (T3).
Run:
    python fit_visibility.py --metar "<Weather Files>" --pm <pm files ...> --out results
    python fit_visibility.py --metar "<Weather Files>" --selftest --out results_selftest
The self-test replaces PM2.5 by values generated from known Q and g on the real
METAR record and checks that the fit recovers them.
"""
import argparse
import glob
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import statsmodels.api as sm

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import metar_qc as mq  # noqa: E402

B_R = 0.0115           # km^-1, Rayleigh scattering of air at 550 nm (Bodhaine et al. 1999), = params_v2.m
IST = timedelta(hours=5, minutes=30)
TEST_WINTER = "2025-26"
N_BOOT = 2000
SEED = 2026
CURRENT_PAPER = dict(Q=3.8, g=0.5)   # values in the draft (Tiwari et al. ratio)


# ----------------------------------------------------------------- loading
def winter_of(t):
    y = t.year if t.month >= 7 else t.year - 1
    return f"{y}-{str(y + 1)[2:]}"


def load_all_metar(folder):
    files = sorted(glob.glob(os.path.join(folder, "*.txt")))
    if not files:
        raise SystemExit(f"no METAR .txt files in {folder}")
    rows = []
    for f in files:
        rows += mq.load_metar(f)
    df = pd.DataFrame(rows)
    df["winter"] = df["time_utc"].map(winter_of)
    return df


def _find_table(raw):
    """Locate the header row of a CPCB CCR export and return a clean frame."""
    for i in range(min(len(raw), 60)):
        cells = [str(c).strip() for c in raw.iloc[i].tolist()]
        low = [c.lower() for c in cells]
        if any(c.startswith("from date") for c in low):
            hdr = cells
            body = raw.iloc[i + 1:].copy()
            body.columns = hdr
            return body
    raise ValueError("no 'From Date' header row found")


def load_pm_file(path):
    """Read one CPCB CCR export (xlsx/xls/csv): From Date, To Date, PM2.5.

    CCR timestamps are Indian Standard Time; each value is the mean over
    [From Date, To Date).  Returns columns start_utc, end_utc, pm25.
    """
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xls"):
        raw = pd.read_excel(path, header=None, dtype=str)
    else:
        raw = pd.read_csv(path, header=None, dtype=str, skip_blank_lines=False)
    tab = _find_table(raw)
    cols = {c.lower(): c for c in tab.columns if isinstance(c, str)}
    c_from = next(cols[k] for k in cols if k.startswith("from date"))
    c_to = next((cols[k] for k in cols if k.startswith("to date")), None)
    pm_cols = [cols[k] for k in cols if k.replace(" ", "").startswith("pm2.5")]
    if len(pm_cols) != 1:
        raise ValueError(f"{path}: expected one PM2.5 column, found {pm_cols}")
    c_pm = pm_cols[0]
    out = pd.DataFrame()
    fmt_try = ["%d-%m-%Y %H:%M", "%d-%m-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"]

    def parse(s):
        s = str(s).strip()
        for fmt in fmt_try:
            try:
                return datetime.strptime(s, fmt)
            except ValueError:
                pass
        return None

    start = tab[c_from].map(parse)
    keep = start.notna()
    tab, start = tab[keep], start[keep]
    end = tab[c_to].map(parse) if c_to else start + timedelta(hours=1)
    dur = (end - start).dt.total_seconds() / 3600.0
    if not np.allclose(dur.dropna(), 1.0):
        raise ValueError(f"{path}: averaging interval is not 1 hour "
                         f"(found {sorted(set(dur.round(3)))}); export with 1-hour criteria")
    out["start_utc"] = (start - IST).dt.tz_localize(timezone.utc)
    out["end_utc"] = (end - IST).dt.tz_localize(timezone.utc)
    out["pm25"] = pd.to_numeric(tab[c_pm].str.strip(), errors="coerce").values
    out["source"] = os.path.basename(path)
    return out


def qc_pm(pm):
    """Drop non-positive values and flat-lined sensor periods (>=4 equal hours)."""
    pm = pm.sort_values("start_utc").drop_duplicates("start_utc").reset_index(drop=True)
    n0 = int(pm["pm25"].notna().sum())
    pm.loc[pm["pm25"] <= 0, "pm25"] = np.nan
    n_nonpos = n0 - int(pm["pm25"].notna().sum())
    v = pm["pm25"].values
    run_id = np.r_[0, np.cumsum(v[1:] != v[:-1])]
    run_len = pd.Series(run_id).map(pd.Series(run_id).value_counts()).values
    stuck = (run_len >= 4) & ~np.isnan(v)
    pm.loc[stuck, "pm25"] = np.nan
    prev_missing = np.r_[True, np.isnan(pm["pm25"].values[:-1])]
    pm["after_gap"] = prev_missing & pm["pm25"].notna().values
    stats = dict(hours_with_value=n0, removed_nonpositive=n_nonpos,
                 removed_flatline=int(stuck.sum()),
                 hours_kept=int(pm["pm25"].notna().sum()),
                 pm_gt_999=int((pm["pm25"] > 999).sum()))
    return pm, stats


# ----------------------------------------------------------------- merging
def hourly_join(met, pm):
    """Average METAR extinction and RH inside each CPCB hour; strict QC."""
    met = met.sort_values("time_utc")
    t = met["time_utc"].values
    rec = []
    if "after_gap" not in pm:
        pm = pm.assign(after_gap=False)
    for s, e, p, src, gap in pm[["start_utc", "end_utc", "pm25", "source", "after_gap"]].itertuples(index=False):
        if not np.isfinite(p):
            continue
        i0 = np.searchsorted(t, np.datetime64(s.tz_convert(None)), "left")
        i1 = np.searchsorted(t, np.datetime64(e.tz_convert(None)), "left")
        sub = met.iloc[i0:i1]
        if len(sub) == 0:
            continue
        if (sub["reasons"] != "").any():   # every report in the hour must pass
            continue
        rec.append(dict(start_utc=s, winter=sub["winter"].iloc[0],
                        day_ist=(s + IST).date().isoformat(), n_reports=len(sub),
                        pm25=p, b_obs=sub["b_obs_km"].mean(),
                        b_obs_unrounded=sub["b_obs_unrounded_km"].mean(),
                        RH=sub["RH"].mean(), vis_mid_m=mq.LN20 / sub["b_obs_km"].mean() * 1000,
                        T_C=sub["T_C"].mean(), Td_C=sub["Td_C"].mean(), source=src,
                        after_gap=bool(gap)))
    return pd.DataFrame(rec)


# ----------------------------------------------------------------- fitting
def design(d, b_col="b_obs"):
    y = np.log((d[b_col].values - B_R) / (1e-3 * d["pm25"].values))
    x = -np.log(1.0 - d["RH"].values)
    return x, y


def fit_robust(d, b_col="b_obs", ols=False):
    x, y = design(d, b_col)
    X = sm.add_constant(x)
    res = sm.OLS(y, X).fit() if ols else sm.RLM(y, X, M=sm.robust.norms.HuberT()).fit()
    lnQ, g = res.params
    return dict(Q=float(math.exp(lnQ)), g=float(g), lnQ=float(lnQ), n=int(len(y)))


def fit_q_only(d):
    """g = 0 (no humidity term): robust location of y."""
    x, y = design(d)
    res = sm.RLM(y, np.ones((len(y), 1)), M=sm.robust.norms.HuberT()).fit()
    return dict(Q=float(math.exp(res.params[0])), g=0.0)


def predict_vis_m(d, Q, g):
    b = 1e-3 * Q * (1.0 - d["RH"].values) ** (-g) * d["pm25"].values + B_R
    return mq.LN20 / b * 1000.0


def scores(d, Q, g):
    vp = predict_vis_m(d, Q, g)
    vo = d["vis_mid_m"].values
    r = np.log(vp) - np.log(vo)
    lo = np.log(vo)
    ss_res = np.sum((np.log(vp) - lo) ** 2)
    ss_tot = np.sum((lo - lo.mean()) ** 2)
    return dict(n=int(len(r)), rmse_lnV=float(np.sqrt(np.mean(r ** 2))),
                bias_lnV=float(np.mean(r)), median_ratio=float(np.exp(np.median(r))),
                MdAPE_pct=float(100 * np.median(np.abs(vp / vo - 1))),
                within_1p5x_pct=float(100 * np.mean(np.abs(r) <= math.log(1.5))),
                R2_lnV=float(1 - ss_res / ss_tot))


def bootstrap(d, n_boot=N_BOOT, block="day", seed=SEED):
    rng = np.random.default_rng(seed)
    key = d["day_ist"] if block == "day" else pd.to_datetime(d["day_ist"]).dt.strftime("%G-W%V")
    groups = {k: idx for k, idx in d.groupby(key).indices.items()}
    keys = np.array(list(groups))
    Qs, gs = [], []
    for _ in range(n_boot):
        pick = rng.choice(keys, size=len(keys), replace=True)
        idx = np.concatenate([groups[k] for k in pick])
        f = fit_robust(d.iloc[idx])
        Qs.append(f["Q"]); gs.append(f["g"])
    ci = lambda a: [float(np.percentile(a, 2.5)), float(np.percentile(a, 97.5))]
    return dict(Q_ci95=ci(Qs), g_ci95=ci(gs), n_blocks=int(len(keys)), block=block)


def x_noise_reliability(d, n_mc=200, seed=SEED):
    """Reliability ratio of x = -ln(1-RH) given integer-rounded METAR T and Td.

    METAR T and Td are rounded to whole degrees, so each carries an error
    ~U(-0.5, 0.5) C.  The attenuation factor of an OLS slope is
    lambda = 1 - var(error in x) / var(x_observed).
    """
    rng = np.random.default_rng(seed)
    T = d["T_C"].values; Td = d["Td_C"].values
    xs = []
    for _ in range(n_mc):
        t = T + rng.uniform(-0.5, 0.5, T.shape)
        td = np.minimum(Td + rng.uniform(-0.5, 0.5, Td.shape), t)
        es = lambda v: np.exp(17.625 * v / (v + 243.04))
        rh = np.clip(es(td) / es(t), 0, 0.999)
        xs.append(-np.log(1 - rh))
    xs = np.array(xs)
    err_var = float(np.mean(np.var(xs, axis=0)))
    x_obs = -np.log(1 - d["RH"].values)
    return dict(err_var=err_var, var_x=float(np.var(x_obs)),
                reliability=float(1 - err_var / np.var(x_obs)))


def residual_bins(d, Q, g, edges=(0.0, 0.4, 0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95)):
    r = np.log(predict_vis_m(d, Q, g)) - np.log(d["vis_mid_m"].values)
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (d["RH"] > lo) & (d["RH"] <= hi)
        m = m.values
        if m.sum() >= 10:
            out.append(dict(RH_lo=lo, RH_hi=hi, n=int(m.sum()),
                            median_resid_lnV=float(np.median(r[m])),
                            iqr=[float(np.percentile(r[m], 25)), float(np.percentile(r[m], 75))]))
    return out


# ----------------------------------------------------------------- figure
def make_figure(test, Q, g, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 8, "figure.facecolor": "white", "axes.facecolor": "white"})
    vp = predict_vis_m(test, Q, g) / 1000; vo = test["vis_mid_m"].values / 1000
    fig, ax = plt.subplots(1, 2, figsize=(7.0, 2.9))
    sc = ax[0].scatter(vo, vp, c=test["RH"], s=5, cmap="viridis", vmin=0.3, vmax=0.95, lw=0)
    lim = [0.3, 8]
    ax[0].plot(lim, lim, "k-", lw=0.8)
    ax[0].plot(lim, [l * 1.5 for l in lim], "k--", lw=0.6)
    ax[0].plot(lim, [l / 1.5 for l in lim], "k--", lw=0.6)
    ax[0].set(xscale="log", yscale="log", xlim=lim, ylim=lim,
              xlabel="Reported visibility (km)", ylabel="Predicted visibility (km)",
              title=f"(a) Held-out winter {TEST_WINTER}")
    from matplotlib.ticker import FixedLocator, NullLocator, FuncFormatter
    for axis in (ax[0].xaxis, ax[0].yaxis):
        axis.set_major_locator(FixedLocator([0.5, 1, 2, 5]))
        axis.set_minor_locator(NullLocator())
        axis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    fig.colorbar(sc, ax=ax[0], label="RH")
    r = np.log(vp) - np.log(vo)
    ax[1].scatter(test["RH"], r, s=4, c="0.6", lw=0)
    bins = residual_bins(test, Q, g)
    ax[1].plot([(b["RH_lo"] + b["RH_hi"]) / 2 for b in bins], [b["median_resid_lnV"] for b in bins],
               "ko-", ms=3, lw=1, label="bin median")
    ax[1].axhline(0, color="k", lw=0.8)
    ax[1].set(xlabel="Relative humidity", ylabel="ln(predicted / reported V)",
              title="(b) Residuals versus humidity", ylim=(-1.5, 1.5))
    ax[1].legend(loc="lower left", frameon=False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


# ----------------------------------------------------------------- main
def metar_summary(met):
    s = {}
    for w, d in met.groupby("winter"):
        reasons = d["reasons"].str.split(";").explode()
        s[w] = dict(reports=int(len(d)), usable=int((d["reasons"] == "").sum()),
                    by_reason={k: int(v) for k, v in reasons[reasons != ""].value_counts().items()})
    return s


def run(met, pm, out, label):
    os.makedirs(out, exist_ok=True)
    hourly = hourly_join(met, pm)
    hourly.to_csv(os.path.join(out, "hourly_merged.csv"), index=False)
    winters = sorted(hourly["winter"].unique())
    train = hourly[hourly["winter"] != TEST_WINTER]
    test = hourly[hourly["winter"] == TEST_WINTER]
    res = dict(label=label, b_R=B_R, n_hours_by_winter=hourly["winter"].value_counts().sort_index().to_dict())

    f = fit_robust(train)
    res["fit_train"] = f
    res["fit_train_ols"] = fit_robust(train, ols=True)
    res["bootstrap_day"] = bootstrap(train, block="day")
    res["bootstrap_week"] = bootstrap(train, n_boot=500, block="week")
    res["x_reliability"] = x_noise_reliability(train)
    res["test"] = {
        "fitted": scores(test, f["Q"], f["g"]),
        "no_humidity_g0": scores(test, **fit_q_only(train)),
        "current_paper_Q3.8_g0.5": scores(test, **CURRENT_PAPER),
    }
    res["fit_no_humidity"] = fit_q_only(train)
    res["residual_bins_test"] = residual_bins(test, f["Q"], f["g"])
    res["residual_bins_train"] = residual_bins(train, f["Q"], f["g"])
    # leave-one-winter-out
    lowo = {}
    for w in winters:
        tr, te = hourly[hourly["winter"] != w], hourly[hourly["winter"] == w]
        fw = fit_robust(tr)
        lowo[w] = dict(Q=fw["Q"], g=fw["g"], **scores(te, fw["Q"], fw["g"]))
    res["leave_one_winter_out"] = lowo
    # sensitivities (refit on the same training hours)
    res["sensitivity"] = {
        "no_mid_step_correction": fit_robust(train, b_col="b_obs_unrounded"),
        "RH_max_0.90": fit_robust(train[train["RH"] <= 0.90]),
        "all_years_fit": fit_robust(hourly),
        "drop_first_hour_after_pm_gap": fit_robust(train[~train["after_gap"]]),
        "pm_ge_10": fit_robust(train[train["pm25"] >= 10]),
    }
    res["fit_all_winters"] = fit_robust(hourly)
    res["bootstrap_all_winters_day"] = bootstrap(hourly, block="day")
    make_figure(test, f["Q"], f["g"], os.path.join(out, "fig_visibility_validation.pdf"))
    with open(os.path.join(out, "fit_summary.json"), "w") as fh:
        json.dump(res, fh, indent=2, default=str)
    return res


def selftest(met, out):
    """Generate PM2.5 from known (Q, g) on the real METAR hours; refit."""
    rng = np.random.default_rng(1)
    Q0, g0 = 2.4, 0.6
    rows = []
    usable = met[met["reasons"] == ""].copy()
    usable["hour_ist"] = (usable["time_utc"] + IST).dt.floor("h")
    for h, d in usable.groupby("hour_ist"):
        b = d["b_obs_km"].mean(); rh = d["RH"].mean()
        pm = (b - B_R) / (1e-3 * Q0 * (1 - rh) ** (-g0)) * math.exp(rng.normal(0, 0.25))
        s_ist = h - IST  # UTC start of this IST clock hour
        rows.append(dict(start_utc=s_ist, end_utc=s_ist + timedelta(hours=1), pm25=pm, source="synthetic"))
    pm = pd.DataFrame(rows)
    res = run(met, pm, out, "selftest Q0=2.4 g0=0.6, lognormal noise sd 0.25")
    print(f"self-test: true Q={Q0}, g={g0}; fitted Q={res['fit_train']['Q']:.3f} "
          f"(95% CI {res['bootstrap_day']['Q_ci95']}), g={res['fit_train']['g']:.3f} "
          f"(95% CI {res['bootstrap_day']['g_ci95']})")
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--metar", required=True)
    ap.add_argument("--pm", nargs="*", default=[])
    ap.add_argument("--out", default="results")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    met = load_all_metar(a.metar)
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "metar_qc_summary.json"), "w") as fh:
        json.dump(metar_summary(met), fh, indent=2)
    if a.selftest:
        selftest(met, a.out)
    elif a.pm:
        frames, stats = [], {}
        for p in a.pm:
            df, st = qc_pm(load_pm_file(p))
            frames.append(df); stats[os.path.basename(p)] = st
        pm = pd.concat(frames, ignore_index=True)
        with open(os.path.join(a.out, "pm_qc_summary.json"), "w") as fh:
            json.dump(stats, fh, indent=2)
        res = run(met, pm, a.out, "CPCB PM2.5 + VIDP METAR")
        print(json.dumps({k: res[k] for k in ("fit_train", "bootstrap_day", "test")}, indent=2))
    else:
        print(json.dumps(metar_summary(met), indent=2))
