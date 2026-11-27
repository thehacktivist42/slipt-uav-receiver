"""chain_model.py -- 10 ms full-chain test: data path and controller path on the same samples.

The channel gain falls by 6 dB and recovers over 10 ms (one bin edge crossed each
way). Every 1 ms window holds exactly 5 frames (5 x 4000 samples), so commands
change only at frame boundaries. The controller is closed loop: the (b, sigma)
and rho decided at the end of ms t set the transmitter and splitter for ms t+1.
Here the PD accumulator is the true sum of the 20 000 ADC samples of the window,
so the RTL computes ACC itself from chain_adc.hex.

Files (vectors/):
  chain_adc.hex       200 000 PD samples (16-bit)
  chain_pv.hex        10 PV codes (24-bit), one per ms, valid at the end of each window
  chain_acc.hex, chain_psum.hex, chain_L.hex, chain_d.hex, chain_k_raw.hex,
  chain_b_code.hex, chain_sigma_code.hex, chain_rho_code.hex, chain_rho_upd.hex  (one line per ms)
  chain_bits.hex, chain_txbits.hex   decided / sent bits, 4 per subcarrier, 50 frames
  chain_errors.hex    bit errors per frame
"""
import math
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "v3" / "analysis"))
import split_check as sc          # noqa: E402
import spec                       # noqa: E402
import dp_model as dp             # noqa: E402
import ctrl_model as cm           # noqa: E402
from lut_gen import build         # noqa: E402

OUT = HERE / "vectors"

if __name__ == "__main__":
    rng = np.random.default_rng(2613)
    _, rows = build()
    O = [r["O_code"] for r in rows]
    E = [r["edge_code"] for r in rows]
    top = rows[9]["edge_used_db"] + 1.5
    g_db = np.array([top, top, top - 3, top - 6, top - 6, top - 6, top - 3, top, top, top])
    pol = cm.Policy()
    # start already linked on the right entry, so the short run exercises changes, not start-up
    pol.k_tx = pol.k_rho = int(np.searchsorted([r["edge_used_db"] for r in rows], top, "right") - 1)
    adc, logs, txbits, rxbits, errs = [], [], [], [], []
    for t in range(10):
        k_tx, k_rho = pol.k_tx, pol.k_rho
        r = rows[k_tx]
        rho = 1.0 if k_rho < 0 else rows[k_rho]["rho"]
        g = 10 ** (g_db[t] / 10)
        bits, s = dp.make_frames(5, rng)
        codes = dp.channel(s, r["b"], r["sigma"], g, 1 - rho, rng)
        o = dp.rx_fixed(codes, 5)
        rb = dp.dec_to_bits(np.array(o["dec"]))
        errs += [int(np.sum(rb[f] != bits[f])) for f in range(5)]
        txbits.append(bits.reshape(-1, 4))
        rxbits.append(rb.reshape(-1, 4))
        adc.append(codes)
        acc = cm.dc_acc(codes)
        Ey = cm.moments(r["b"], r["sigma"])[1]
        pv = min(max(int(round(sc.R_pv * rho * g * Ey / spec.PV_LSB_A)), 0), (1 << spec.PV_BITS) - 1)
        p = cm.power_sum(acc, pv)
        L, z = cm.log2_unit(p)
        d, k_raw = cm.index(L, z, O[k_tx], E)
        upd = pol.step(k_raw)
        logs.append(dict(acc=acc, pv=pv, psum=p, L=L, d=d if d is not None else 0, k_raw=k_raw,
                         b_code=rows[pol.k_tx]["b_code"], sigma_code=rows[pol.k_tx]["sigma_code"],
                         rho_code=(1 << 16) - 1 if pol.k_rho < 0 else rows[pol.k_rho]["rho_code"],
                         rho_upd=upd))
        print(f"ms {t}: g {g_db[t]:6.2f} dB, entry tx {k_tx:2d} rho {k_rho:2d} -> k_raw {k_raw:2d}, "
              f"next tx {pol.k_tx:2d} rho {pol.k_rho:2d}, bit errors {sum(errs[-5:])}")
    dp.write_lines("chain_adc.hex", np.concatenate(adc), 16)
    widths = {"acc": spec.ACC_BITS, "pv": spec.PV_BITS, "psum": spec.PSUM_BITS, "L": 22, "d": 24,
              "k_raw": 5, "b_code": 16, "sigma_code": 16, "rho_code": 16, "rho_upd": 1}
    for k, w in widths.items():
        dp.write_lines(f"chain_{k}.hex", [x[k] for x in logs], w)
    for name, arr in (("chain_bits.hex", rxbits), ("chain_txbits.hex", txbits)):
        b = np.concatenate(arr)
        dp.write_lines(name, b[:, 0] << 3 | b[:, 1] << 2 | b[:, 2] << 1 | b[:, 3], 4)
    dp.write_lines("chain_errors.hex", errs, 16)
    nb = sum(x.size for x in txbits)
    print(f"total BER {sum(errs)/nb:.2e} over {nb} bits; initial state tx = rho = entry "
          f"{int(np.searchsorted([r['edge_used_db'] for r in rows], top, 'right') - 1)}")
