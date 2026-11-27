"""fig_split.py -- paper figure: harvested power and split versus channel gain.

Joint optimum (b, sigma, rho), the 16-entry table actually stored in the ROM
(golden/vectors/lut_table.csv, quantised and made monotonic), and fixed photodiode
taps of 1 % and 10 % with the transmitter still adaptive.
"""
import csv
import pathlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402
import numpy as np                # noqa: E402

import split_check as sc          # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
tab = list(csv.DictReader(open(ROOT / "golden" / "vectors" / "lut_table.csv")))
edges = np.array([float(r["edge_used_db"]) for r in tab])

g_min = sc.threshold_db()
gd = np.linspace(-62, -15, 400)
opt_h, opt_r, tab_h, tab_r = [], [], [], []
fix = {0.01: [], 0.10: []}
for x in gd:
    g = 10 ** (x / 10)
    r = sc.best(g)
    opt_h.append(r["harv"] if r else np.nan)
    opt_r.append(r["rho"] if r else np.nan)
    k = np.searchsorted(edges, x, side="right") - 1
    if k < 0:
        tab_h.append(np.nan); tab_r.append(np.nan)
    else:
        e = tab[k]
        rho, Ex = float(e["rho"]), float(e["Ex"])
        tab_h.append(sc.harvest(sc.R_pv * rho * g * Ex)); tab_r.append(rho)
    for u in fix:
        f = sc.best(g, u_fixed=u)
        fix[u].append(f["harv"] if f else np.nan)

fig, ax = plt.subplots(2, 1, figsize=(3.5, 3.6), sharex=True)
ax[0].semilogy(gd, 1e3 * np.array(opt_h), "k-", lw=1.2, label="joint optimum")
ax[0].semilogy(gd, 1e3 * np.array(tab_h), "C0--", lw=1, label="16-entry table")
ax[0].semilogy(gd, 1e3 * np.array(fix[0.10]), "C1:", lw=1.2, label="fixed tap 10 %")
ax[0].semilogy(gd, 1e3 * np.array(fix[0.01]), "C3-.", lw=1, label="fixed tap 1 %")
ax[0].set_ylabel("Harvested power (mW)")
ax[0].set_ylim(1e-6, 30)
ax[0].legend(fontsize=6.5, loc="lower right")
ax[0].grid(True, which="major", lw=0.3)
ax[1].plot(gd, opt_r, "k-", lw=1.2, label=r"$\rho^\ast$")
ax[1].step(gd, tab_r, "C0--", lw=1, where="post", label="table")
ax[1].axvline(g_min, color="gray", ls=":", lw=1)
ax[1].set_ylabel(r"Split $\rho$")
ax[1].set_xlabel("Channel gain $h$ (dB)")
ax[1].set_ylim(0, 1.02)
ax[1].legend(fontsize=6.5, loc="lower right")
ax[1].grid(True, lw=0.3)
fig.tight_layout()
out = HERE.parent / "results" / "fig_split.pdf"
fig.savefig(out)
print(f"saved {out}; outage threshold {g_min:.2f} dB")
