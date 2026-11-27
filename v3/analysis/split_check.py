"""split_check.py -- DCO-OFDM SLIPT with a split receiver (paper Sections III-IV).

Receiver: a beam splitter sends a fraction rho of the received light to a PV
harvester and u = 1 - rho to a photodiode (PD) that carries the data.
Transmitter: laser output x = clip(b + s, 0, P_peak), s ~ N(0, sigma^2).

  harvested  = F * I_pv * V_t * ln(1 + I_pv / I_0),   I_pv = R_pv * rho * (g E[x] + P_amb)
  PD SNR     = (R u g K sigma)^2 /
               (2 q R u (g E[x] + P_amb) B_n + 4 k T B_n / R_L + (R u g)^2 var_clip)
  rate       = (B / 2) log2(1 + SNR)                  (real-valued DCO-OFDM)

B is the sample rate (20 MS/s). A real DCO-OFDM signal sampled at B occupies
0 .. B/2, so the receiver noise bandwidth is B_n = B / 2.

For fixed (b, sigma), SNR >= S = 2^(2 R_min / B) - 1 is a quadratic in u:
  R^2 g^2 (K^2 sigma^2 - S var_clip) u^2 - 2 q R (g E[x] + P_amb) B_n S u - S * 4kTB_n/R_L >= 0
so the smallest feasible u (largest rho) is its positive root, and the joint
optimum over (b, sigma, rho) needs only a search over (b, sigma).

Checks reported:
  1. joint optimum (b*, sigma*, rho*) versus channel gain g;
  2. a 16-entry table over g holding (b, sigma, rho), indexed conservatively;
  3. fixed photodiode taps u = 1, 2, 5, 10 % (transmitter still adaptive):
     energy relative to the joint optimum and the weakest channel that still
     meets R_min (the outage threshold).
"""
import json
import pathlib

import numpy as np
from scipy.stats import norm

P = json.load(open(pathlib.Path(__file__).resolve().parent.parent / "data" / "params.json"))
q, kB = 1.602176634e-19, 1.380649e-23
R, R_pv = P["resp"], P["pv_resp"]
B, RL, T = P["B_opt"], P["R_load"], P["T_kelvin"]
B_n = B / 2                      # noise bandwidth of the real baseband signal
F, I0, Vt = P["pv_F"], P["pv_I0"], P["pv_Vt"]
P_peak, R_min = 2.0, 50e6
S = 2 ** (2 * R_min / B) - 1
TH = 4 * kB * T * B_n / RL

b = np.linspace(0.01, 2.0, 200)[:, None]
sg = np.logspace(-4, 0, 240)[None, :]


def clipped_moments(b, s):
    a, c = -b / s, (P_peak - b) / s
    Pc = 1 - norm.cdf(c)
    mid = norm.cdf(c) - norm.cdf(a)
    m1t = b * mid + s * (norm.pdf(a) - norm.pdf(c))
    m2t = ((b ** 2 + s ** 2) * mid + 2 * b * s * (norm.pdf(a) - norm.pdf(c))
           + s ** 2 * (a * norm.pdf(a) - c * norm.pdf(c)))
    Ey = m1t + P_peak * Pc
    return Ey, m2t + P_peak ** 2 * Pc - Ey ** 2


K = norm.cdf((P_peak - b) / sg) - norm.cdf(-b / sg)       # Bussgang gain
Ey, Vy = clipped_moments(b, sg)
var_clip = np.maximum(Vy - (K * sg) ** 2, 0)
headroom = K ** 2 * sg ** 2 - S * var_clip                # > 0 needed for any rate


def harvest(i):
    return F * i * Vt * np.log1p(i / I0)


def u_min(g, P_amb=0.0):
    """Smallest PD fraction meeting R_min, per (b, sigma); inf if impossible."""
    a = R ** 2 * g ** 2 * headroom
    bq = 2 * q * R * (g * Ey + P_amb) * B_n * S
    cq = S * TH
    with np.errstate(divide="ignore", invalid="ignore"):
        u = (bq + np.sqrt(bq ** 2 + 4 * a * cq)) / (2 * a)
    return np.where(headroom > 0, u, np.inf)


def best(g, P_amb=0.0, u_fixed=None):
    """Maximise harvested power over (b, sigma[, rho]) subject to R >= R_min."""
    um = u_min(g, P_amb)
    if u_fixed is None:
        ok = um <= 1.0
        u = np.where(ok, um, np.nan)
    else:
        ok = um <= u_fixed
        u = np.where(ok, u_fixed, np.nan)
    if not ok.any():
        return None
    h = harvest(R_pv * (1 - u) * (g * Ey + P_amb))
    h = np.where(ok, h, -1.0)
    i = np.unravel_index(np.argmax(h), h.shape)
    return dict(b=float(b[i[0], 0]), s=float(sg[0, i[1]]), rho=float(1 - u[i]),
                harv=float(h[i]), um=um, ok=ok)


def eval_config(g, cfg, P_amb=0.0):
    """Harvest and feasibility of a fixed (b, sigma, rho) at channel gain g."""
    ib = int(np.argmin(abs(b[:, 0] - cfg["b"])))
    js = int(np.argmin(abs(sg[0] - cfg["s"])))
    um = u_min(g, P_amb)[ib, js]
    u = 1 - cfg["rho"]
    return harvest(R_pv * cfg["rho"] * (g * Ey[ib, js] + P_amb)), bool(um <= u + 1e-12)


def threshold_db(u_fixed=None, P_amb=0.0):
    """Weakest channel gain (dB) at which R_min can still be met."""
    lo, hi = -90.0, -10.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if best(10 ** (mid / 10), P_amb, u_fixed) is None:
            lo = mid
        else:
            hi = mid
    return hi


if __name__ == "__main__":
    print(f"R_min = {R_min/1e6:.0f} Mb/s over B = {B/1e6:.0f} MHz -> SNR >= {10*np.log10(S):.1f} dB;"
          f" P_peak = {P_peak} W; responsivities PD {R} A/W, PV {R_pv} A/W")
    g_min = threshold_db()
    print(f"\n1) Joint optimum. Weakest usable channel gain: {g_min:.1f} dB")
    print("   g(dB)  b*(W)  sigma*(mW)  rho*      harvest(mW)")
    for gd in [g_min + 0.5, -40, -35, -30, -25, -20, -15]:
        r = best(10 ** (gd / 10))
        print(f"   {gd:6.1f}  {r['b']:.2f}   {1e3*r['s']:8.2f}  {r['rho']:.5f}   {1e3*r['harv']:.4f}")

    # 2) 16-entry table over g, conservative (config of the bin's lower edge)
    lo_db, hi_db = np.ceil(g_min * 2) / 2, -15.0
    edges = np.linspace(lo_db, hi_db, 17)
    tables = {e: best(10 ** (e / 10)) for e in edges[:-1]}
    loss, viol, n, e_tab, e_opt = [], 0, 0, 0.0, 0.0
    for gd in np.linspace(lo_db, hi_db - 1e-6, 400):
        ex = best(10 ** (gd / 10))
        e = edges[np.searchsorted(edges, gd, side="right") - 1]
        hv, ok = eval_config(10 ** (gd / 10), tables[e])
        n += 1; viol += (not ok); loss.append(hv / ex["harv"])
        e_tab += hv * ok; e_opt += ex["harv"]
    print(f"\n2) 16-entry table over {lo_db:.1f}..{hi_db:.0f} dB holding (b, sigma, rho): "
          f"mean ratio {100*np.mean(loss):.2f} % of the joint optimum (uniform in dB), "
          f"energy-weighted {100*e_tab/e_opt:.2f} %, worst {100*np.min(loss):.1f} %, "
          f"rate violations {viol}/{n}")

    # 3) fixed photodiode taps, transmitter still adaptive
    print("\n3) Fixed photodiode tap u (rho = 1 - u), transmitter adaptive:")
    print("   tap     outage threshold (dB)  loss of range (dB)  energy vs joint optimum where both work")
    gd_grid = np.linspace(g_min, -15, 300)
    for u in [0.01, 0.02, 0.05, 0.10]:
        th = threshold_db(u_fixed=u)
        ratios, ef, eo = [], 0.0, 0.0
        for gd in gd_grid:
            fx = best(10 ** (gd / 10), u_fixed=u)
            if fx is None:
                continue
            opt = best(10 ** (gd / 10))["harv"]
            ratios.append(fx["harv"] / opt); ef += fx["harv"]; eo += opt
        print(f"   {100*u:4.0f} %   {th:8.1f}               {th - g_min:5.1f}            "
              f"mean {100*np.mean(ratios):.2f} %, energy-weighted {100*ef/eo:.2f} %, worst {100*np.min(ratios):.2f} %")
    print("\n   With 1 mW of ambient light at the receiver:")
    g_amb = threshold_db(P_amb=1e-3)
    for u in [None, 0.01, 0.05]:
        lab = "adaptive" if u is None else f"tap {100*u:.0f} %"
        print(f"   {lab:9s} threshold {threshold_db(u_fixed=u, P_amb=1e-3):6.1f} dB")
