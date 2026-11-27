"""Bit-accurate integer model of the SNN -- the golden reference for the RTL.

Only integer add, arithmetic shift, compare and saturate are used, at the
exact widths chosen. Whatever this model outputs is what the SystemVerilog
must output, bit for bit (Weeks 9-10 testbench).
"""
import math
from dataclasses import dataclass, field

import numpy as np

from common import N_TICKS
from snn_model import LEAK_SHIFT, THETA, Z_MAX


def _sat(x, bits):
    lo, hi = -(1 << (bits - 1)), (1 << (bits - 1)) - 1
    return np.clip(x, lo, hi)


@dataclass
class IntSNN:
    w1: np.ndarray            # (16, 4) int
    w2: np.ndarray            # (8, 16) int
    w3: np.ndarray            # (1, 8)  int
    th1: int
    th2: int
    b_out: int
    lut_shift: int
    lut: np.ndarray           # 256 entries, uint8, address = idx + 128
    w_bits: int = 8
    mem_bits: int = 16
    scales: dict = field(default_factory=dict)

    @classmethod
    def from_float(cls, state, w_bits=8, mem_bits=16):
        """Per-layer symmetric quantisation of a TTFSSNN state_dict."""
        qmax = 2 ** (w_bits - 1) - 1
        W1, W2, W3 = (state[k].cpu().numpy() for k in ("fc1.weight", "fc2.weight", "fc3.weight"))
        b = float(state["b_out"])
        S = {}
        q = {}
        for name, W in (("l1", W1), ("l2", W2), ("l3", W3)):
            S[name] = qmax / max(np.abs(W).max(), 1e-8)
            q[name] = np.clip(np.round(W * S[name]), -qmax - 1, qmax).astype(np.int64)
        th1 = int(round(THETA * S["l1"]))
        th2 = int(round(THETA * S["l2"]))
        b_int = int(round(b * S["l3"]))
        # Output LUT: z = U_out / S3 -> rho = 1 - 10^-z, 8-bit. 128 positive entries
        # cover z in [0, ~Z_MAX + 1]. Each bin uses its LOWER edge and floor(), so
        # quantisation can only make rho smaller (never starves the photodiode).
        k = max(0, math.ceil(math.log2((Z_MAX + 1) * S["l3"] / 128)))
        idx = np.arange(-128, 128)
        z_lo = np.clip(idx * (1 << k) / S["l3"], 0, Z_MAX)
        lut = np.floor(255 * (1 - 10 ** (-z_lo))).astype(np.int64)
        return cls(q["l1"], q["l2"], q["l3"], th1, th2, b_int, k, lut, w_bits, mem_bits, S)

    def run(self, latencies, trace=False):
        """latencies (B, 4) ints in 0..T_max -> rho_u8 (B,), op counts, optional trace."""
        lat = np.asarray(latencies, dtype=np.int64)
        B = lat.shape[0]
        mb = self.mem_bits
        u1 = np.zeros((B, self.w1.shape[0]), np.int64)
        u2 = np.zeros((B, self.w2.shape[0]), np.int64)
        u3 = np.full(B, self.b_out, np.int64)
        n_syn = np.zeros(B, np.int64)
        n_spk = np.zeros(B, np.int64)
        tr = []
        for t in range(N_TICKS):
            s_in = (lat == t).astype(np.int64)                   # (B, 4)
            # layer 1: leak (shift-subtract), add weights of spiking inputs, fire, reset
            u1 = _sat(u1 - (u1 >> LEAK_SHIFT) + s_in @ self.w1.T, mb)
            s1 = (u1 >= self.th1).astype(np.int64)
            u1 = u1 - s1 * self.th1
            # layer 2
            u2 = _sat(u2 - (u2 >> LEAK_SHIFT) + s1 @ self.w2.T, mb)
            s2 = (u2 >= self.th2).astype(np.int64)
            u2 = u2 - s2 * self.th2
            # output accumulator (no leak, no reset)
            u3 = _sat(u3 + (s2 @ self.w3.T)[:, 0], mb)
            n_syn += s_in.sum(1) * self.w1.shape[0] + s1.sum(1) * self.w2.shape[0] + s2.sum(1) * self.w3.shape[0]
            n_spk += s1.sum(1) + s2.sum(1)
            if trace:
                tr.append((t, s_in.copy(), s1.copy(), s2.copy(), u3.copy()))
        idx = np.clip(u3 >> self.lut_shift, -128, 127)
        rho_u8 = self.lut[idx + 128]
        n_neur = self.w1.shape[0] + self.w2.shape[0]
        ops = {
            "synaptic_adds": n_syn,                              # event-driven, data dependent
            "leak_shift_subs": np.full(B, n_neur * N_TICKS),     # fixed per inference
            "threshold_compares": np.full(B, n_neur * N_TICKS),
            "reset_subs": n_spk,
            "lut_reads": np.ones(B, np.int64),
        }
        return (rho_u8, ops, tr) if trace else (rho_u8, ops)
