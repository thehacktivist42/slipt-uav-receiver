"""Week 8: per-layer quantisation, bit-width sweep, golden vectors for the RTL.

  1. Loads the float and the QAT-fine-tuned SNN (results/*.pt).
  2. Sweeps weight bits {4, 6, 8} x membrane bits {10, 12, 16} on the TEST flights
     with the bit-accurate integer model, and reports RMSE vs rho*, energy and outage.
  3. Picks the 8-bit-weight configuration with the narrowest membrane that stays
     within 2 % of the 16-bit RMSE, and exports everything the RTL needs:
       ../golden/weights_l{1,2,3}.mem, lut.mem, config.json,
       test_inputs.mem, test_expected.mem, trace_first16.txt
  4. Saves test-set predictions for benchmark.py.
"""
import json

import numpy as np
import pandas as pd
import torch

from common import FEATURES, N_TICKS, RESULTS, T_MAX, evaluate, load_dataset, splits, ttfs_spikes
from int_model import IntSNN
from snn_model import LEAK_SHIFT, TTFSSNN

from common import TAG
GOLDEN = (RESULTS / "golden") if TAG else (RESULTS.parent / "golden")
GOLDEN.mkdir(exist_ok=True)


def hexs(v, bits):
    return f"{int(v) & ((1 << bits) - 1):0{(bits + 3) // 4}X}"


def float_predict(state, X):
    h1, n_in = state["fc1.weight"].shape
    m = TTFSSNN(n_in=n_in, h1=h1, h2=state["fc2.weight"].shape[0])
    m.load_state_dict(state)
    m.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(X), 8192):
            out.append(m(ttfs_spikes(X[i:i + 8192])).numpy())
    return np.concatenate(out)


def score(rho, te):
    p, ok = evaluate(rho, te.Pr_opt.to_numpy())
    feas = te.feasible.to_numpy() > 0.5
    e_ratio = p.sum() / te.P_star.sum()
    avoidable_outage = np.mean(~ok & feas)
    rmse = np.sqrt(np.mean((rho - te.rho_star.to_numpy()) ** 2))
    return rmse, e_ratio, avoidable_outage


def main():
    df = load_dataset()
    _, _, te = splits(df)
    X = te[FEATURES].to_numpy(int)
    s_float = torch.load(RESULTS / "snn_float.pt")
    s_qat = torch.load(RESULTS / "snn_qat.pt")

    rho_float = float_predict(s_float, X)
    rho_qat_float = float_predict(s_qat, X)
    rows = [("float32 (no QAT)", "-", "-", *score(rho_float, te))]
    print(f"float SNN: RMSE {rows[0][3]:.4f}  energy {100 * rows[0][4]:.2f} % of oracle  avoidable outage {100 * rows[0][5]:.2f} %")

    best_cfg, results = None, {}
    for src_name, state in (("PTQ", s_float), ("QAT", s_qat)):
        for wb in (4, 6, 8):
            for mb in (10, 12, 16):
                q = IntSNN.from_float(state, w_bits=wb, mem_bits=mb)
                rho_u8, ops = q.run(X)
                rho = rho_u8 / 255.0
                r = score(rho, te)
                results[(src_name, wb, mb)] = (q, rho, ops, r)
                rows.append((src_name, wb, mb, *r))
                print(f"{src_name} w{wb} m{mb}: RMSE {r[0]:.4f}  energy {100 * r[1]:.2f} %  avoidable outage {100 * r[2]:.2f} %")
    sweep = pd.DataFrame(rows, columns=["model", "weight_bits", "mem_bits", "rmse", "energy_vs_oracle", "avoidable_outage"])
    sweep.to_csv(RESULTS / "bitwidth_sweep.csv", index=False)

    # Narrowest membrane that reproduces the 16-bit integer model (outputs within
    # 1 LSB on >= 99.9 % of test samples), i.e. no saturation effects.
    ref = np.round(results[("QAT", 8, 16)][1] * 255)
    for mb in (10, 12, 16):
        agree = np.mean(np.abs(np.round(results[("QAT", 8, mb)][1] * 255) - ref) <= 1)
        print(f"membrane {mb} bits: {100 * agree:.2f} % of outputs within 1 LSB of 16-bit")
        if agree >= 0.999:
            best_cfg = ("QAT", 8, mb)
            break
    q, rho_int, ops, r = results[best_cfg]
    print(f"\nchosen: {best_cfg}  RMSE {r[0]:.4f}")

    # ---- operation counts (from the integer model, per inference)
    opstat = {k: {"mean": float(v.mean()), "max": int(v.max())} for k, v in ops.items()}
    opstat["total_mean"] = float(sum(v.mean() for v in ops.values()))
    opstat["total_max"] = int(sum(v for v in ops.values()).max())
    print("ops per inference:", json.dumps(opstat, indent=1))

    # ---- golden files for the RTL
    wb, mb = q.w_bits, q.mem_bits
    for name, W in (("l1", q.w1), ("l2", q.w2), ("l3", q.w3)):
        with open(GOLDEN / f"weights_{name}.mem", "w") as f:
            for row in W:                                     # one line per post-synaptic neuron
                f.write(" ".join(hexs(w, wb) for w in row) + "\n")
    with open(GOLDEN / "lut.mem", "w") as f:                  # address = (U_out >>> shift) + 128
        for v in q.lut:
            f.write(hexs(v, 8) + "\n")
    cfg = {"weight_bits": wb, "mem_bits": mb, "leak_shift": LEAK_SHIFT, "n_ticks": N_TICKS, "t_max": T_MAX,
           "theta_l1": q.th1, "theta_l2": q.th2, "b_out_init": q.b_out, "lut_shift": q.lut_shift,
           "scales": {k: float(v) for k, v in q.scales.items()}, "topology": [q.w1.shape[1], q.w1.shape[0], q.w2.shape[0], 1],
           "update_rule": "U <- sat(U - (U >>> leak_shift) + sum_w_of_spiking_inputs); "
                          "spike = (U >= theta); if spike: U <- U - theta. Output: U3 <- sat(U3 + w3.s2), "
                          "no leak/reset, starts at b_out_init. rho_u8 = lut[clip(U3 >>> lut_shift, -128, 127) + 128]",
           "ops_per_inference": opstat}
    with open(GOLDEN / "config.json", "w") as f:
        json.dump(cfg, f, indent=2)
    with open(GOLDEN / "test_inputs.mem", "w") as f:          # one 4-bit latency per input, per line
        for row in X:
            f.write(" ".join(f"{v:X}" for v in row) + "\n")
    rho_u8 = np.round(rho_int * 255).astype(int)
    with open(GOLDEN / "test_expected.mem", "w") as f:
        for v in rho_u8:
            f.write(hexs(v, 8) + "\n")
    _, _, tr = q.run(X[:16], trace=True)
    with open(GOLDEN / "trace_first16.txt", "w") as f:
        f.write("# tick | sample | input spikes | L1 spikes (16) | L2 spikes (8) | U_out\n")
        for t, s_in, s1, s2, u3 in tr:
            for b in range(16):
                f.write(f"{t:2d} {b:2d} {''.join(map(str, s_in[b]))} {''.join(map(str, s1[b]))} "
                        f"{''.join(map(str, s2[b]))} {u3[b]}\n")
    print(f"golden vectors written to {GOLDEN} ({len(X)} test samples)")

    np.save(RESULTS / "pred_snn_float.npy", rho_float)
    np.save(RESULTS / "pred_snn_int.npy", rho_int)
    with open(RESULTS / "snn_ops.json", "w") as f:
        json.dump({"config": list(best_cfg), **opstat}, f, indent=2)


if __name__ == "__main__":
    main()
