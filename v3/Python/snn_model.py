"""TTFS spiking network that the FPGA can copy operation for operation.

Per inference (one flight sample):
  * every membrane starts at 0 (no state carried between samples),
  * each of the 4 inputs spikes exactly once, at tick t_spike = round(T_max(1-X)),
  * the network runs N_TICKS = T_max + 1 + n_extra ticks,
  * hidden LIF update per tick:  U <- U - U*2^-LEAK_SHIFT + I ;  spike if U >= theta ;
    on a spike U <- U - theta   (hardware: shift, add, compare, subtract),
  * the output neuron is a pure accumulator (no leak, no reset) starting at b_out,
  * U_out is read as z = -log10(1 - rho), the log of the photodiode share.
    Because rho* = 1 - P_id,min / P_r, z* is a straight line in the channel
    gain (dB), so the network only has to learn a near-linear map. An 8-bit
    lookup table turns z back into rho in hardware (rounding DOWN for safety).
No hidden biases, so the datapath only ever adds a weight when a spike arrives.
"""
import torch
import torch.nn as nn
from snntorch import surrogate

from common import N_TICKS

LEAK_SHIFT = 3                       # beta = 1 - 2^-3 = 0.875
BETA = 1.0 - 2.0 ** -LEAK_SHIFT
THETA = 1.0
Z_MAX = 3.0                          # rho capped at 1 - 10^-3
spike_fn = surrogate.fast_sigmoid(slope=25)


def z_target(rho_star):
    """rho* -> z* = -log10(1 - rho*), clipped to [0, Z_MAX] (outage rho* = 1 -> Z_MAX)."""
    return -torch.log10(torch.clamp(1 - rho_star, min=10 ** -Z_MAX, max=1.0))


def rho_from_z(z):
    return 1 - 10 ** (-torch.clamp(z, 0.0, Z_MAX))


def fake_quant(w, bits):
    """Symmetric per-tensor fake quantisation with a straight-through gradient."""
    qmax = 2 ** (bits - 1) - 1
    s = qmax / w.detach().abs().max().clamp_min(1e-8)
    wq = torch.round(w * s).clamp(-qmax - 1, qmax) / s
    return w + (wq - w).detach()


class TTFSSNN(nn.Module):
    def __init__(self, n_in=4, h1=16, h2=8):
        super().__init__()
        self.fc1 = nn.Linear(n_in, h1, bias=False)
        self.fc2 = nn.Linear(h1, h2, bias=False)
        self.fc3 = nn.Linear(h2, 1, bias=False)
        self.b_out = nn.Parameter(torch.tensor(2.0))   # initial value of the output accumulator
        self.qat_bits = None                           # set to e.g. 8 for quantisation-aware fine-tuning

    def _w(self, layer):
        return fake_quant(layer.weight, self.qat_bits) if self.qat_bits else layer.weight

    def forward(self, spikes, return_counts=False, raw=False):
        """spikes: (N_TICKS, B, n_in) -> rho (B,)  [or z = U_out if raw=True]."""
        T, B, _ = spikes.shape
        w1, w2, w3 = self._w(self.fc1), self._w(self.fc2), self._w(self.fc3)
        u1 = spikes.new_zeros(B, w1.shape[0])
        u2 = spikes.new_zeros(B, w2.shape[0])
        u3 = self.b_out.expand(B).clone()
        n1 = n2 = 0.0
        for t in range(T):
            u1 = BETA * u1 + spikes[t] @ w1.t()
            s1 = spike_fn(u1 - THETA)
            u1 = u1 - s1 * THETA
            u2 = BETA * u2 + s1 @ w2.t()
            s2 = spike_fn(u2 - THETA)
            u2 = u2 - s2 * THETA
            u3 = u3 + (s2 @ w3.t()).squeeze(-1)
            if return_counts:
                n1 = n1 + s1.detach().sum(1)
                n2 = n2 + s2.detach().sum(1)
        if raw:
            return u3
        rho = rho_from_z(u3)
        if return_counts:
            return rho, n1, n2
        return rho


assert N_TICKS > 0
