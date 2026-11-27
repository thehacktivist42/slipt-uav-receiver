"""DCO-OFDM SLIPT check: is the optimal (DC bias b, modulation depth sigma) a
hard, many-input decision, or again a function of one or two scalars?
Model (Bussgang clipping, DC harvested by PV, AC carries data):
  laser output x = clip(b + s, 0, P_peak), s ~ N(0, sigma^2)
  harvested    = F * I_DC * V_t * ln(1 + I_DC / I_0),  I_DC = R * g * E[x]
  data SNR     = (R g K sigma)^2 / (2 q R (g E[x] + P_amb) B + 4kTB/R_L + (R g)^2 var_clip)
  rate         = (B/2) log2(1 + SNR)          (Hermitian symmetry)
  maximise harvest s.t. rate >= R_min, over a (b, sigma) grid."""
import numpy as np
from scipy.stats import norm
import json
P = json.load(open(__import__('pathlib').Path(__file__).resolve().parent.parent / 'data' / 'params.json'))
q, kB = 1.602e-19, 1.381e-23
R, B, RL, T = P['resp'], P['B_opt'], P['R_load'], P['T_kelvin']
F, I0, Vt = P['pv_F'], P['pv_I0'], P['pv_Vt']     # PV model, paper eq. 7
P_peak, R_min = 2.0, 50e6

b = np.linspace(0.02, 2.0, 100)[:, None]
sg = np.linspace(0.005, 1.0, 120)[None, :]
lo, hi = (0 - b) / sg, (P_peak - b) / sg
K = norm.cdf(hi) - norm.cdf(lo)                               # Bussgang gain
# moments of the clipped signal y = clip(b+s): E[y], E[y^2] via truncated normal + clip masses
def clipped_moments(b, s):
    a, c = -b / s, (P_peak - b) / s
    Pa, Pc = norm.cdf(a), 1 - norm.cdf(c)
    mid = norm.cdf(c) - norm.cdf(a)
    m1t = b * mid + s * (norm.pdf(a) - norm.pdf(c))
    m2t = (b**2 + s**2) * mid + 2 * b * s * (norm.pdf(a) - norm.pdf(c)) + s**2 * (a * norm.pdf(a) - c * norm.pdf(c))
    Ey = m1t + P_peak * Pc
    Ey2 = m2t + P_peak**2 * Pc
    return Ey, Ey2 - Ey**2
Ey, Vy = clipped_moments(b, sg)
var_clip = np.maximum(Vy - (K * sg)**2, 0)

def best(g, P_amb=0.0):
    i_dc = R * g * Ey                                 # AC/DC receiver: same cell
    harv = F * i_dc * Vt * np.log1p(i_dc / I0)
    noise = 2*q*R*(g*Ey + P_amb)*B + 4*kB*T*B/RL + (R*g)**2 * var_clip
    rate = B/2 * np.log2(1 + (R*g*K*sg)**2 / noise)
    ok = rate >= R_min
    if not ok.any():
        return None
    h = np.where(ok, harv, -1); i = np.unravel_index(np.argmax(h), h.shape)
    return dict(b=b[i[0],0], s=sg[0,i[1]], harv=harv[i], rate=rate[i], ok=ok, harv_grid=harv)

gs_db = np.linspace(-60, -15, 46)
print(" g(dB)  b*(W)  sigma*(W)  harvest(mW)  [no ambient]   | with sunlight background 1 mW: b*  sigma*")
res = {}
for gd in gs_db:
    g = 10**(gd/10); r0 = best(g); r1 = best(g, 1e-3)
    res[gd] = r0
    if r0 and int(gd) % 5 == 0:
        s1 = f"{r1['b']:.2f}  {r1['s']:.3f}" if r1 else "infeasible"
        print(f"{gd:6.0f}  {r0['b']:.2f}   {r0['s']:.3f}     {1e3*r0['harv']:.3f}      | {s1}")
# Table test: 16-entry table over g (4-bit, conservative: use config optimal at the bin's LOWER edge)
edges = np.linspace(-60, -15, 17)
loss = []; viol = 0; n = 0
for gd in np.linspace(-58, -15, 400):
    g = 10**(gd/10); ex = best(g)
    if ex is None: continue
    lo_edge = edges[np.searchsorted(edges, gd, side='right') - 1]
    tb = best(10**(lo_edge/10))
    if tb is None: continue
    # evaluate the table's config at the true g
    ib = np.argmin(abs(b[:,0]-tb['b'])); js = np.argmin(abs(sg[0]-tb['s']))
    harv = ex['harv_grid'][ib, js]; ok = ex['ok'][ib, js]
    n += 1; viol += (not ok); loss.append(harv / ex['harv'])
print(f"\n16-entry table over received gain: mean energy {100*np.mean(loss):.2f}% of exact optimum, worst {100*np.min(loss):.1f}%, rate violations {viol}/{n}")
