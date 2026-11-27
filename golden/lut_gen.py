"""lut_gen.py -- build the 16-entry controller table and its ROM files.

The entries come from the joint optimisation of v3/analysis/split_check.py
(paper Section IV): for the lower edge g_j of each bin, the transmitter bias b,
the signal standard deviation sigma and the split rho that maximise harvested
power while the photodiode still meets R_min.

Every rounding step is conservative:
  * bin edges (log2 g) are rounded UP, so an entry is only chosen above its edge;
  * rho is rounded DOWN, so the photodiode never gets less light than needed;
  * each entry is re-checked with the quantised b, sigma, rho at the quantised
    edge, using the exact clipped-Gaussian formulas; rho is lowered one LSB at a
    time until the rate constraint holds;
  * rho is made non-decreasing in k (see the comment in build());
  * O_k (log2 offset, see SPEC.md) is rounded UP, so the measured gain is never
    overestimated.

Outputs (in vectors/):
  lut.mem    16 lines, 72-bit words {b[71:56], sigma[55:40], rho[39:24], O[23:0]}
  edges.mem  16 lines, 24-bit two's complement log2(g_j) in Q7.16
  lut_table.csv  the same table in physical units, for the paper and for checking
"""
import math
import pathlib
import sys

import numpy as np
from scipy.stats import norm

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "v3" / "analysis"))
import split_check as sc          # noqa: E402  (grids and formulas of Section IV)
import spec                       # noqa: E402

OUT = HERE / "vectors"


def moments(b, s):
    """K, E[x], clipping-noise variance for scalar b, sigma (exact formulas)."""
    K = float(norm.cdf((sc.P_peak - b) / s) - norm.cdf(-b / s))
    Ey, Vy = sc.clipped_moments(np.float64(b), np.float64(s))
    Ey, Vy = float(Ey), float(Vy)
    return K, Ey, max(Vy - (K * s) ** 2, 0.0)


def u_min_exact(g, b, s, P_amb=0.0):
    """Smallest photodiode fraction meeting R_min at gain g for this (b, sigma)."""
    K, Ey, vc = moments(b, s)
    head = K ** 2 * s ** 2 - sc.S * vc
    if head <= 0:
        return math.inf
    a = sc.R ** 2 * g ** 2 * head
    bq = 2 * sc.q * sc.R * (g * Ey + P_amb) * sc.B_n * sc.S
    cq = sc.S * sc.TH
    return (bq + math.sqrt(bq ** 2 + 4 * a * cq)) / (2 * a)


def snr_db(g, u, b, s, P_amb=0.0):
    K, Ey, vc = moments(b, s)
    sig = (sc.R * u * g * K * s) ** 2
    noise = (2 * sc.q * sc.R * u * (g * Ey + P_amb) * sc.B_n + sc.TH
             + (sc.R * u * g) ** 2 * vc)
    return 10 * math.log10(sig / noise)


def build():
    g_min = sc.threshold_db()
    lo_db, hi_db = math.ceil(g_min * 2) / 2, -15.0
    edges_db = np.linspace(lo_db, hi_db, spec.N_ENTRIES + 1)[:-1]
    F = 2 ** spec.LOG_FRAC
    rows = []
    for j, e_db in enumerate(edges_db):
        e_code = math.ceil(math.log2(10 ** (e_db / 10)) * F)
        g_q = 2.0 ** (e_code / F)                       # edge actually used (>= e_db)
        cfg = sc.best(g_q)
        b_code = min(round(cfg["b"] * 2 ** 15), 2 ** 16 - 1)
        s_code = min(round(cfg["s"] * 2 ** 16), 2 ** 16 - 1)
        b_q, s_q = b_code / 2 ** 15, s_code / 2 ** 16
        rho_code = math.floor(cfg["rho"] * 2 ** 16)
        um = u_min_exact(g_q, b_q, s_q)
        while rho_code > 0 and 1 - rho_code / 2 ** 16 < um:
            rho_code -= 1
        rho_q = rho_code / 2 ** 16
        assert 1 - rho_q >= um, f"entry {j} infeasible"
        K, Ey, vc = moments(b_q, s_q)
        O_code = math.ceil((math.log2(Ey) + spec.PSUM_TO_LOG2W) * F)
        harv = sc.harvest(sc.R_pv * rho_q * g_q * Ey)
        rows.append(dict(k=j, edge_db=e_db, edge_code=e_code, edge_used_db=10 * math.log10(g_q),
                         b=b_q, sigma=s_q, rho=rho_q, b_code=b_code, sigma_code=s_code,
                         rho_code=rho_code, Ex=Ey, O_code=O_code,
                         snr_db_at_edge=snr_db(g_q, 1 - rho_q, b_q, s_q),
                         harvest_mW_at_edge=1e3 * harv))
    # rho must not decrease with the index: the update policy may hold an older,
    # lower entry for rho while (b, sigma) already follow a higher one, and that
    # mix is only guaranteed feasible if rho[k_rho] <= rho[k_tx].
    for j in range(len(rows) - 2, -1, -1):
        if rows[j]["rho_code"] > rows[j + 1]["rho_code"]:
            r = rows[j]
            r["rho_code"] = rows[j + 1]["rho_code"]
            r["rho"] = r["rho_code"] / 2 ** 16
            g_q = 2.0 ** (r["edge_code"] / F)
            r["snr_db_at_edge"] = snr_db(g_q, 1 - r["rho"], r["b"], r["sigma"])
            r["harvest_mW_at_edge"] = 1e3 * sc.harvest(sc.R_pv * r["rho"] * g_q * r["Ex"])
    return g_min, rows


def write(rows):
    OUT.mkdir(exist_ok=True)
    with open(OUT / "lut.mem", "w") as f:
        for r in rows:
            O = r["O_code"] & 0xFFFFFF
            word = (r["b_code"] << 56) | (r["sigma_code"] << 40) | (r["rho_code"] << 24) | O
            f.write(f"{word:018X}\n")
    with open(OUT / "edges.mem", "w") as f:
        for r in rows:
            f.write(f"{r['edge_code'] & 0xFFFFFF:06X}\n")
    keys = list(rows[0].keys())
    with open(OUT / "lut_table.csv", "w") as f:
        f.write(",".join(keys) + "\n")
        for r in rows:
            f.write(",".join(f"{r[k]:.6g}" if isinstance(r[k], float) else str(r[k]) for k in keys) + "\n")


if __name__ == "__main__":
    g_min, rows = build()
    write(rows)
    S_db = 10 * math.log10(sc.S)
    print(f"outage threshold {g_min:.2f} dB; required SNR {S_db:.2f} dB; "
          f"table {rows[0]['edge_db']:.2f} .. -15 dB in {rows[1]['edge_db']-rows[0]['edge_db']:.4f} dB steps")
    print(" k  edge(dB)  used(dB)  b(W)     sigma(mW)  rho       E[x](W)  SNR@edge  harvest(mW)")
    for r in rows:
        print(f"{r['k']:2d}  {r['edge_db']:7.3f}  {r['edge_used_db']:7.3f}  {r['b']:.5f}  "
              f"{1e3*r['sigma']:8.3f}  {r['rho']:.6f}  {r['Ex']:.5f}  {r['snr_db_at_edge']:6.3f}   "
              f"{r['harvest_mW_at_edge']:.5f}")
