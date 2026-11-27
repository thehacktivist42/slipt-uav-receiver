"""Independent check of the golden files: re-implements the integer datapath
from ../golden/*.mem + config.json ONLY (no import of the training code) and
confirms it reproduces test_expected.mem. Use this as the reading guide for
writing the SystemVerilog: every line here maps to one piece of hardware.
"""
import json
from pathlib import Path

import sys
G = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "golden"


def s(hexstr, bits):
    v = int(hexstr, 16)
    return v - (1 << bits) if v >= 1 << (bits - 1) else v


def load_mem(name, bits):
    return [[s(h, bits) for h in line.split()] for line in open(G / name) if line.strip()]


cfg = json.load(open(G / "config.json"))
wb, mb = cfg["weight_bits"], cfg["mem_bits"]
W1, W2, W3 = (load_mem(f"weights_l{i}.mem", wb) for i in (1, 2, 3))
lut = [int(line, 16) for line in open(G / "lut.mem") if line.strip()]
inputs = [[int(h, 16) for h in line.split()] for line in open(G / "test_inputs.mem") if line.strip()]
expected = [int(line, 16) for line in open(G / "test_expected.mem") if line.strip()]
LO, HI = -(1 << (mb - 1)), (1 << (mb - 1)) - 1
sat = lambda x: max(LO, min(HI, x))


def infer(lat):
    u1, u2, u3 = [0] * len(W1), [0] * len(W2), cfg["b_out_init"]
    for t in range(cfg["n_ticks"]):
        s0 = [1 if l == t else 0 for l in lat]                       # TTFS input: 4-bit counter == latency
        s1 = []
        for j, w in enumerate(W1):                                   # layer 1 neurons
            u = u1[j] - (u1[j] >> cfg["leak_shift"]) + sum(wi for wi, si in zip(w, s0) if si)
            u = sat(u)
            f = u >= cfg["theta_l1"]
            u1[j] = u - cfg["theta_l1"] if f else u
            s1.append(int(f))
        s2 = []
        for j, w in enumerate(W2):                                   # layer 2 neurons
            u = u2[j] - (u2[j] >> cfg["leak_shift"]) + sum(wi for wi, si in zip(w, s1) if si)
            u = sat(u)
            f = u >= cfg["theta_l2"]
            u2[j] = u - cfg["theta_l2"] if f else u
            s2.append(int(f))
        u3 = sat(u3 + sum(wi for wi, si in zip(W3[0], s2) if si))    # output accumulator
    idx = max(-128, min(127, u3 >> cfg["lut_shift"]))
    return lut[idx + 128]


n = min(3000, len(inputs))
bad = sum(infer(inputs[i]) != expected[i] for i in range(n))
print(f"checked {n} test vectors from the golden files: {n - bad} match, {bad} mismatch")
assert bad == 0
