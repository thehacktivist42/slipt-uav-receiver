"""ctrl_model.py -- bit-exact golden model of the controller path (RTL guide blocks 10, 13-16).

Blocks, in order (all integer arithmetic, see SPEC.md for every width):
  1  DC accumulator   ACC  = sum of 20 000 signed 16-bit PD samples       (31-bit signed)
  2  power estimate   P_sum = PV * 20000 + (ACC << 2), clamped at 0         (40-bit unsigned)
  3  log unit         L = floor(log2 P_sum) in Q6.16 (leading one + 32-entry fraction table)
  4  index            d = L - O[k_tx];  k_raw = #(edges <= d) - 1           (-1 = outage)
  5  table            (b, sigma) of entry max(k_raw, 0); rho of entry k_rho (all ones if -1)
  6  update policy    rho down at once; rho up only after HOLD_MS ms in a row with
                      k_raw > k_rho, to the smallest k_raw seen in those ms

Test cases written to vectors/ (one value per line, hex, two's complement where signed):
  dcacc_*      block 1 alone, sample level (3 windows of 20 000 samples)
  log_*        block 3 alone (edge cases and random values)
  ctrl_<case>_*  blocks 2-6 together, one line per 1 ms decision, for
                 ramp (strong -> weak -> strong), step (one bin edge), dip (8 ms fade),
                 flight (one held-out test flight of the v2 simulator, closed loop)

The flight case is closed loop: the inputs of millisecond t+1 depend on the
commands decided at the end of millisecond t, so the input file was produced
with this model in the loop. An RTL that matches the model bit for bit
reproduces exactly the same commands from the same inputs.
"""
import csv
import math
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "v3" / "analysis"))
import split_check as sc          # noqa: E402
import spec                       # noqa: E402
from lut_gen import build, moments, u_min_exact   # noqa: E402

OUT = HERE / "vectors"
F = 2 ** spec.LOG_FRAC
# fraction table: floor(log2(1 + m/32) * 2^16), always <= the true value
LOG_TAB = [math.floor(math.log2(1 + m / 32) * F) for m in range(32)]


# ------------------------------------------------------------------ blocks
def dc_acc(samples):
    """Block 1: sum of one window of signed PD codes."""
    a = int(np.sum(np.asarray(samples, dtype=np.int64)))
    assert -(1 << (spec.ACC_BITS - 1)) <= a < (1 << (spec.ACC_BITS - 1))
    return a


def power_sum(acc, pv):
    """Block 2: P_sum = PV*20000 + ACC*4, clamped to [0, 2^40-1]."""
    p = pv * spec.PV_MULT + (acc << spec.ACC_SHIFT)
    return min(max(p, 0), (1 << spec.PSUM_BITS) - 1)


def log2_unit(p):
    """Block 3: returns (L, zero_flag). L = e*2^16 + LOG_TAB[m], Q6.16 unsigned."""
    if p <= 0:
        return 0, 1
    e = p.bit_length() - 1
    m = (p >> (e - 5)) & 31 if e >= 5 else (p << (5 - e)) & 31
    return e * F + LOG_TAB[m], 0


def index(L, zero, O_k, edges):
    """Block 4: d = L - O_k (signed), k_raw = number of edges <= d, minus 1."""
    if zero:
        return None, -1
    d = L - O_k
    return d, sum(1 for e in edges if d >= e) - 1


class Policy:
    """Block 6 state: k_tx (entry being transmitted), k_rho, up counter, running min."""

    def __init__(self):
        self.k_tx, self.k_rho, self.cnt, self.umin = 0, -1, 0, 0

    def step(self, k_raw):
        rho_upd = 0
        if k_raw < self.k_rho:
            self.k_rho, self.cnt, rho_upd = k_raw, 0, 1
        elif k_raw > self.k_rho:
            self.umin = k_raw if self.cnt == 0 else min(self.umin, k_raw)
            self.cnt += 1
            if self.cnt == spec.HOLD_MS:
                self.k_rho, self.cnt, rho_upd = self.umin, 0, 1
        else:
            self.cnt = 0
        self.k_tx = max(k_raw, 0)
        return rho_upd


# ------------------------------------------------------------------ physics (testbench side)
def pd_stats(g, u, k, rows, P_amb=0.0):
    """Mean and variance (in ADC codes) of one PD sample, entry k transmitting."""
    r = rows[k]
    _, Ey, _ = moments(r["b"], r["sigma"])
    Vy = float(sc.clipped_moments(np.float64(r["b"]), np.float64(r["sigma"]))[1])
    mean = sc.R * u * (g * Ey + P_amb)
    var = (sc.R * u * g) ** 2 * Vy + 2 * sc.q * sc.R * u * (g * Ey + P_amb) * sc.B_n + sc.TH
    return mean / spec.PD_LSB_A, var / spec.PD_LSB_A ** 2 + 1 / 12, Ey


def make_inputs(g, k_tx, k_rho, rows, rng):
    """ACC and PV for one ms (Gaussian approximation of the 20 000-sample sum)."""
    rho = 1.0 if k_rho < 0 else rows[k_rho]["rho"]
    mu, var, Ey = pd_stats(g, 1 - rho, k_tx, rows)
    acc = int(round(rng.normal(spec.WINDOW * mu, math.sqrt(spec.WINDOW * var))))
    pv = int(round(sc.R_pv * rho * g * Ey / spec.PV_LSB_A))
    pv = min(max(pv, 0), (1 << spec.PV_BITS) - 1)
    return acc, pv, rho, Ey


# ------------------------------------------------------------------ runs
def run(g_ms, rows, rng):
    """Closed loop over a per-ms gain trace g_ms (array of (g_start, g_mid, g_end))."""
    O = [r["O_code"] for r in rows]
    E = [r["edge_code"] for r in rows]
    pol, log = Policy(), []
    for t, (g0, gm, g1) in enumerate(g_ms):
        k_tx, k_rho = pol.k_tx, pol.k_rho
        acc, pv, rho, Ey = make_inputs(gm, k_tx, k_rho, rows, rng)
        p = power_sum(acc, pv)
        L, z = log2_unit(p)
        d, k_raw = index(L, z, O[k_tx], E)
        upd = pol.step(k_raw)
        # physical check of the ms that was just measured (configuration k_tx, rho)
        g_lo = min(g0, g1)
        if k_rho < 0:
            ok = None
        else:
            ok = (1 - rho) >= u_min_exact(g_lo, rows[k_tx]["b"], rows[k_tx]["sigma"]) - 1e-15
        harv = sc.harvest(sc.R_pv * rho * gm * Ey)
        log.append(dict(t=t, g_db=10 * math.log10(gm), acc=acc, pv=pv, psum=p, L=L,
                        d=d if d is not None else 0, k_raw=k_raw, k_tx_next=pol.k_tx,
                        k_rho_next=pol.k_rho, rho_upd=upd,
                        b_code=rows[pol.k_tx]["b_code"], sigma_code=rows[pol.k_tx]["sigma_code"],
                        rho_code=(1 << 16) - 1 if pol.k_rho < 0 else rows[pol.k_rho]["rho_code"],
                        k_tx=k_tx, k_rho=k_rho, rate_ok=ok, harvest_W=harv))
    return log


def per_ms(g_db_ms):
    """(start, mid, end) gains per ms from a gain trace given at ms boundaries (dB)."""
    g = 10 ** (np.asarray(g_db_ms) / 10)
    gm = 10 ** ((np.asarray(g_db_ms[:-1]) + np.asarray(g_db_ms[1:])) / 20)
    return list(zip(g[:-1], gm, g[1:]))


def flight_trace(flight=None):
    import pandas as pd
    d = pd.read_csv(HERE.parent / "v2" / "data" / "dataset.csv")
    d["gdb"] = 10 * np.log10(d.g_opt)
    test = d[d.split == 2]
    if flight is None:   # the test flight whose gain range covers the table best
        st = test.groupby("flight").gdb.agg(["min", "max"])
        cover = np.minimum(st["max"], -15) - np.maximum(st["min"], -62)
        flight = int(cover.idxmax())
    f = test[test.flight == flight].sort_values("t")
    t_ms = np.arange(0, round(f.t.max() * 1000) + 1)
    g_db = np.interp(t_ms / 1000, f.t.values, f.gdb.values)   # linear in dB between 20 ms samples
    return flight, g_db


def scripted(rows):
    e = [r["edge_used_db"] for r in rows]
    ramp = np.concatenate([np.linspace(-14, -62, 241), np.linspace(-62, -14, 241)[1:]])
    mid = (e[7] + e[8]) / 2
    step = np.concatenate([np.full(30, e[8] + 0.6), np.full(30, e[8] - 0.6), np.full(31, e[8] + 0.6)])
    dip = np.concatenate([np.full(30, e[10] + 1.0), np.full(8, e[6] + 1.0), np.full(33, e[10] + 1.0)])
    _ = mid
    return {"ramp": ramp, "step": step, "dip": dip}


# ------------------------------------------------------------------ writers
def hx(v, bits):
    return f"{v & ((1 << bits) - 1):0{(bits + 3) // 4}X}"


def write_case(name, log):
    cols = {"acc": spec.ACC_BITS, "pv": spec.PV_BITS, "psum": spec.PSUM_BITS, "L": 22, "d": 24,
            "k_raw": 5, "b_code": 16, "sigma_code": 16, "rho_code": 16, "rho_upd": 1}
    for c, bits in cols.items():
        with open(OUT / f"ctrl_{name}_{c}.hex", "w") as f:
            f.writelines(hx(r[c], bits) + "\n" for r in log)
    with open(OUT / f"ctrl_{name}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(log[0].keys()))
        w.writeheader()
        w.writerows(log)


def summary(name, log, rows, ideal):
    n = len(log)
    linked = [r for r in log if r["k_rho"] >= 0]
    viol = sum(1 for r in linked if not r["rate_ok"])
    feas = [r for r in log if r["g_db"] >= ideal["g_min"]]
    avoid = sum(1 for r in feas if r["k_rho"] < 0)
    e_ctrl = sum(r["harvest_W"] for r in log if r["k_rho"] >= 0)
    e_opt = sum(ideal["harv"](r["g_db"]) for r in log if r["g_db"] >= ideal["g_min"])
    print(f"{name:7s}: {n:5d} ms, rate violations {viol}/{len(linked)} linked ms, "
          f"outage while feasible {avoid}/{len(feas)} ms, "
          f"harvest while linked {100*e_ctrl/max(e_opt,1e-30):.1f} % of the joint optimum, "
          f"rho updates {sum(r['rho_upd'] for r in log)}")


def ideal_curve():
    g_min = sc.threshold_db()
    grid = np.arange(math.ceil(g_min * 20) / 20, -9.99, 0.05)
    h = np.array([sc.best(10 ** (x / 10))["harv"] for x in grid])
    return dict(g_min=g_min, harv=lambda x: float(np.interp(x, grid, h)))


def dcacc_vectors(rows, rng):
    """Block 1 alone: 3 windows of real PD samples (strong, weak, outage-dark)."""
    cases = [(10 ** (-25 / 10), 12, 12), (10 ** (-55 / 10), 1, 1), (10 ** (-55 / 10), 0, -1)]
    samples, sums = [], []
    for g, k_tx, k_rho in cases:
        rho = 1.0 if k_rho < 0 else rows[k_rho]["rho"]
        mu, var, _ = pd_stats(g, 1 - rho, k_tx, rows)
        x = np.round(rng.normal(mu, math.sqrt(var - 1 / 12), spec.WINDOW)).astype(np.int64)
        x = np.clip(x, -(1 << 15), (1 << 15) - 1)
        samples.append(x)
        sums.append(dc_acc(x))
    with open(OUT / "dcacc_in.hex", "w") as f:
        for x in samples:
            f.writelines(hx(int(v), 16) + "\n" for v in x)
    with open(OUT / "dcacc_out.hex", "w") as f:
        f.writelines(hx(s, spec.ACC_BITS) + "\n" for s in sums)


def log_vectors(rng):
    with open(OUT / "logtab.mem", "w") as f:            # the 32-entry fraction ROM of the log unit
        f.writelines(f"{v:04X}\n" for v in LOG_TAB)
    vals = [0, 1, 2, 3, 31, 32, 33, 63, 64, 65, 1 << 20, (1 << 20) + (1 << 15),
            (1 << 39) - 1, (1 << 40) - 1]
    vals += [int(v) for v in rng.integers(1, 1 << 40, 200, dtype=np.int64)]
    vals += [int(2 ** rng.uniform(0, 40)) for _ in range(200)]
    with open(OUT / "log_in.hex", "w") as f, open(OUT / "log_out.hex", "w") as g:
        for v in vals:
            L, z = log2_unit(v)
            f.write(hx(v, 40) + "\n")
            g.write(hx((z << 22) | L, 23) + "\n")          # {zero_flag, L[21:0]}
    err = [math.log2(v) - log2_unit(v)[0] / F for v in vals if v > 0]
    print(f"log unit: max error {max(err)*10*math.log10(2):.3f} dB (always under-estimates: "
          f"{min(err) >= 0})")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    rng = np.random.default_rng(2611)
    _, rows = build()
    dcacc_vectors(rows, rng)
    log_vectors(rng)
    ideal = ideal_curve()
    for name, gdb in scripted(rows).items():
        log = run(per_ms(gdb), rows, rng)
        write_case(name, log)
        summary(name, log, rows, ideal)
    fl, gdb = flight_trace()
    log = run(per_ms(gdb), rows, rng)
    write_case("flight", log)
    print(f"flight = test flight {fl}, gain {gdb.min():.1f} .. {gdb.max():.1f} dB")
    summary("flight", log, rows, ideal)
