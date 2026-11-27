"""dp_model.py -- golden model of the OFDM data path (RTL guide blocks 3-9 and 11).

Transmitter and channel are floating point; the receiver is integer-only and is
the bit-exact reference for the RTL. A floating-point receiver with the same
structure is kept for the BER comparison.

Receiver blocks (SPEC.md gives every width and rounding rule):
  3   CP removal / frame FSM : frame = preamble, training, 48 data symbols; 80 samples each
  4   64-point FFT           : the SDF core of fft-fpga (fft_pipelined.sv), radix-2 DIF, input = ADC code
                               sign-extended to 24 bits, twiddles Q1.15 (16-bit, quarter-wave ROM, 1.0 = 32767),
                               every stage a+b and ((a-b)W + 2^14) >>> 15, no scaling; |output| <= 2^21
  5   reorder                : DIF output is bit reversed; vectors are given in both orders
  6   channel estimate       : H_k = Y_k * T_k on the training symbol (T_k = +-1, a sign flip),
                               then smoothed across subcarriers: (H_{k-1} + 2 H_k + H_{k+1}) >> 2 with
                               rounding; the two end subcarriers use (H_1 + H_2) >> 1, (H_30 + H_31) >> 1
      block shift            : s = max(0, bitlen(max |Re H|,|Im H|) - 15); H18 = H >> s, Y18 = Y >> s
  7   equaliser              : Z = Y18 * conj(H18)   (37-bit re/im)
  8   slicer                 : P = |H18|^2, T = (P * 41449) >> 16 (2A|H|^2), per axis
                               z >= 0: +3 if z >= T else +1;  z < 0: -3 if z < -T else -1
                               Gray bits per axis: -3 -> 00, -1 -> 01, +1 -> 11, +3 -> 10
  9   error counter
  11  EVM / SNR (per frame)  : Zhat = (P * a * 20724) >> 16 per axis, e = Z - Zhat,
                               q = max(0, bitlen(max P) - 20), SS += (Zhat>>q)^2, ES += (e>>q)^2

Usage: python dp_model.py            (writes vectors/ and results/)
"""
import json
import math
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "v3" / "analysis"))
import split_check as sc          # noqa: E402
import spec                       # noqa: E402
from spec import round_shift, sat  # noqa: E402

OUT, RES = HERE / "vectors", HERE / "results"
N, A = spec.N_FFT, spec.QAM_A
SC = np.array(spec.DATA_SC)
GRAY = {(0, 0): -3, (0, 1): -1, (1, 1): 1, (1, 0): 3}
INV_GRAY = {v: k for k, v in GRAY.items()}
CA = round(2 ** 16 * A)                     # 20724
def _q15(v):
    v = round(v * 32768.0)
    return 32767 if v == 32768 else v


# Quarter-wave ROM exactly as generate_twiddle.py writes it (N/4 = 16 entries) ...
ROM_RE = np.array([_q15(math.cos(-2 * math.pi * k / N)) for k in range(N // 4)], dtype=np.int64)
ROM_IM = np.array([_q15(math.sin(-2 * math.pi * k / N)) for k in range(N // 4)], dtype=np.int64)
# ... and the twiddle that twiddle_fetch.sv makes from it for index 0..31:
# k < 16: (re, im) = ROM[k];  k >= 16: (re, im) = (ROM_im[k-16], -ROM_re[k-16])
TW_RE = np.concatenate([ROM_RE, ROM_IM])
TW_IM = np.concatenate([ROM_IM, -ROM_RE])
BITREV = np.array([int(f"{k:06b}"[::-1], 2) for k in range(N)])
_r = np.random.default_rng(64)
TRAIN = _r.choice([-1, 1], size=31)          # training signs for subcarriers 1..31 (fixed, in ROM)
PRE = np.zeros(N, complex)                   # Schmidl-Cox preamble: even subcarriers only
PRE[2:32:2] = math.sqrt(2) * _r.choice([-1, 1], size=15)


# ---------------------------------------------------------------- transmitter (float)
def bits_to_qam(bits):
    """bits (..., 31, 4) -> complex QAM values (+-1, +-3 levels, NOT yet scaled by A)."""
    re = np.vectorize(lambda a, b: GRAY[(a, b)])(bits[..., 0], bits[..., 1])
    im = np.vectorize(lambda a, b: GRAY[(a, b)])(bits[..., 2], bits[..., 3])
    return re + 1j * im


def ofdm_time(Xh):
    """Xh (nsym, 64) Hermitian spectrum -> real time symbols with CP (nsym, 80)."""
    s = np.real(np.fft.ifft(Xh, axis=1)) * N        # s[n] = sum_k X_k e^{j2pi kn/N}
    return np.concatenate([s[:, -spec.N_CP:], s], axis=1)


def hermitian(Xd):
    """Xd (nsym, 31) values on subcarriers 1..31 -> full 64-point spectrum."""
    X = np.zeros((Xd.shape[0], N), complex)
    X[:, 1:32] = Xd
    X[:, 33:] = np.conj(Xd[:, ::-1])
    return X


def make_frames(n_frames, rng):
    bits = rng.integers(0, 2, size=(n_frames, spec.N_DATA_SYM, 31, 4))
    Xd = A * bits_to_qam(bits)
    syms = []
    for f in range(n_frames):
        Xf = np.vstack([PRE[None, :], hermitian(TRAIN[None, :].astype(complex)), hermitian(Xd[f])])
        syms.append(ofdm_time(Xf))
    s = np.concatenate(syms).reshape(-1)               # unit-energy symbols: var(s) = 62
    return bits, s / math.sqrt(62)                     # normalised: var = 1 on data symbols


def channel(s_norm, b, sigma, g, u, rng, noise_var=None, pd_bw=None, P_amb=0.0):
    """Clip, apply the optical channel and the PD, add noise, quantise to 16-bit codes."""
    x = np.clip(b + sigma * s_norm, 0.0, sc.P_peak)
    i = sc.R * u * (g * x + P_amb)
    if pd_bw is not None:                              # first-order PD/amplifier response
        al = math.exp(-2 * math.pi * pd_bw / spec.F_S)
        y, prev = np.empty_like(i), i[0]
        for n in range(len(i)):
            prev = al * prev + (1 - al) * i[n]
            y[n] = prev
        i = y
    if noise_var is None:                              # shot + thermal over B/2 (paper Eq. 9)
        noise_var = 2 * sc.q * sc.R * u * (g * np.mean(x) + P_amb) * sc.B_n + sc.TH
    i = i + rng.normal(0, math.sqrt(noise_var), i.shape)
    code = np.round(i / spec.PD_LSB_A).astype(np.int64)
    return np.clip(code, -(1 << 15), (1 << 15) - 1)


# ---------------------------------------------------------------- receiver, fixed point
def fft_fixed(xr, xi):
    """64-point radix-2 DIF on int64 arrays (nsym, 64). Returns bit-reversed output and sat count."""
    xr, xi = xr.copy(), xi.copy()
    nsat = 0
    for st in range(6):
        half = N >> (st + 1)
        for start in range(0, N, 2 * half):
            j = np.arange(half)
            i1, i2 = start + j, start + j + half
            ar, ai, br, bi = xr[:, i1], xi[:, i1], xr[:, i2], xi[:, i2]
            sr, si = ar + br, ai + bi                       # no scaling (stage.sv)
            dr, di = ar - br, ai - bi
            wr, wi = TW_RE[j << st], TW_IM[j << st]
            pr = round_shift(dr * wr - di * wi, spec.TW_FRAC)   # complex_multiply.sv
            pi = round_shift(dr * wi + di * wr, spec.TW_FRAC)
            out = [sr, si, pr, pi]
            for k, v in enumerate(out):
                s_ = sat(v, spec.FFT_W)
                nsat += int(np.count_nonzero(s_ != v))
                out[k] = s_
            xr[:, i1], xi[:, i1], xr[:, i2], xi[:, i2] = out
    return xr, xi, nsat


def smooth_fixed(h):
    """[1 2 1]/4 across subcarriers (round half up); ends use (h0 + h1)/2."""
    out = np.empty_like(h)
    out[1:-1] = round_shift(h[:-2] + 2 * h[1:-1] + h[2:], 2)
    out[0] = round_shift(h[0] + h[1], 1)
    out[-1] = round_shift(h[-2] + h[-1], 1)
    return out


def smooth_float(h):
    out = np.empty_like(h)
    out[..., 1:-1] = (h[..., :-2] + 2 * h[..., 1:-1] + h[..., 2:]) / 4
    out[..., 0] = (h[..., 0] + h[..., 1]) / 2
    out[..., -1] = (h[..., -2] + h[..., -1]) / 2
    return out


def rx_fixed(codes, n_frames):
    """Integer receiver. Returns a dict of every block output."""
    sym = codes.reshape(n_frames, spec.SYMS_PER_FRAME, spec.N_SYM)[:, :, spec.N_CP:]
    xin = sym.reshape(-1, N) << spec.FFT_IN_SHIFT
    br, bi, nsat = fft_fixed(xin, np.zeros_like(xin))
    Yr = br[:, BITREV].reshape(n_frames, spec.SYMS_PER_FRAME, N)   # natural order
    Yi = bi[:, BITREV].reshape(n_frames, spec.SYMS_PER_FRAME, N)
    out = dict(fft_rev_re=br, fft_rev_im=bi, fft_re=Yr, fft_im=Yi, fft_sat=nsat,
               shift=[], hraw_re=[], hraw_im=[], hs_re=[], hs_im=[], h_re=[], h_im=[], p=[], thr=[], z_re=[], z_im=[], dec=[], ss=[], es=[], q=[])
    for f in range(n_frames):
        Rr, Ri = Yr[f, 1, SC] * TRAIN, Yi[f, 1, SC] * TRAIN          # sign flip only
        Hr, Hi = smooth_fixed(Rr), smooth_fixed(Ri)
        m = int(max(np.abs(Hr).max(), np.abs(Hi).max()))
        s = max(0, m.bit_length() - 15)
        shr = (lambda v: round_shift(v, s)) if s > 0 else (lambda v: v)
        H18r, H18i = sat(shr(Hr), spec.EQ_W), sat(shr(Hi), spec.EQ_W)
        P = H18r * H18r + H18i * H18i
        T = round_shift(P * spec.SLICE_C, 16)
        Y18r = sat(shr(Yr[f, 2:, :][:, SC]), spec.EQ_W)
        Y18i = sat(shr(Yi[f, 2:, :][:, SC]), spec.EQ_W)
        Zr = Y18r * H18r + Y18i * H18i
        Zi = Y18i * H18r - Y18r * H18i
        dec = []
        for z in (Zr, Zi):
            d = np.where(z >= 0, np.where(z >= T, 3, 1), np.where(z < -T, -3, -1))
            dec.append(d)
        q = max(0, int(P.max()).bit_length() - 20)
        ss = es = 0
        for z, d in zip((Zr, Zi), dec):
            zh = round_shift(P * d * CA, 16)
            e = z - zh
            zq = round_shift(zh, q) if q > 0 else zh
            eq = round_shift(e, q) if q > 0 else e
            ss += int(np.sum(zq * zq))
            es += int(np.sum(eq * eq))
        for k, v in (("shift", s), ("hraw_re", Rr), ("hraw_im", Ri), ("hs_re", Hr), ("hs_im", Hi), ("h_re", H18r), ("h_im", H18i), ("p", P), ("thr", T),
                     ("z_re", Zr), ("z_im", Zi), ("dec", np.stack(dec, -1)), ("ss", ss),
                     ("es", es), ("q", q)):
            out[k].append(v)
    return out


def rx_float(s_rx, n_frames):
    """Same receiver in double precision (s_rx: received samples, any scale)."""
    sym = s_rx.reshape(n_frames, spec.SYMS_PER_FRAME, spec.N_SYM)[:, :, spec.N_CP:]
    Y = np.fft.fft(sym, axis=2)
    H = smooth_float(Y[:, 1, SC] * TRAIN)
    Z = Y[:, 2:, SC] * np.conj(H)[:, None, :]
    T = 2 * A * np.abs(H) ** 2
    dec = []
    for z in (Z.real, Z.imag):
        dec.append(np.where(z >= 0, np.where(z >= T[:, None, :], 3, 1),
                            np.where(z < -T[:, None, :], -3, -1)))
    return np.stack(dec, -1)


def dec_to_bits(dec):
    d = np.asarray(dec)
    b = np.zeros(d.shape[:-1] + (4,), dtype=int)
    for lv, (b0, b1) in INV_GRAY.items():
        for ax in (0, 1):
            msk = d[..., ax] == lv
            b[..., 2 * ax][msk] = b0
            b[..., 2 * ax + 1][msk] = b1
    return b


# ---------------------------------------------------------------- vectors
def hx(v, bits):
    return f"{int(v) & ((1 << bits) - 1):0{(bits + 3) // 4}X}"


def write_lines(name, vals, bits):
    with open(OUT / name, "w") as f:
        f.writelines(hx(v, bits) + "\n" for v in np.asarray(vals).reshape(-1))


def write_pairs(name, re, im, bits):
    with open(OUT / name, "w") as f:
        for a, b in zip(np.asarray(re).reshape(-1), np.asarray(im).reshape(-1)):
            f.write(hx((int(a) & ((1 << bits) - 1)) << bits | (int(b) & ((1 << bits) - 1)), 2 * bits) + "\n")


def fft_unit_vectors(rng):
    """Block 4 alone: impulse, tone, full scale, random."""
    n = np.arange(N)
    cases = {
        "impulse": np.where(n == 0, 32767, 0),
        "tone": np.round(20000 * np.cos(2 * np.pi * 5 * n / N)),
        "fullscale": np.where(n % 2 == 0, 32767, -32768),
        "dcmax": np.full(N, 32767),
        "random": rng.integers(-32768, 32768, N),
    }
    worst = 0.0
    for name, x in cases.items():
        x = np.asarray(x, dtype=np.int64)[None, :]
        br, bi, nsat = fft_fixed(x << spec.FFT_IN_SHIFT, np.zeros_like(x))
        write_lines(f"fft_{name}_in.hex", x, 16)
        write_pairs(f"fft_{name}_out_bitrev.hex", br, bi, spec.FFT_W)
        write_pairs(f"fft_{name}_out.hex", br[:, BITREV], bi[:, BITREV], spec.FFT_W)
        ref = np.fft.fft((x << spec.FFT_IN_SHIFT).astype(float))
        err = np.max(np.abs(br[0, BITREV] + 1j * bi[0, BITREV] - ref[0]))
        worst = max(worst, err)
        assert nsat == 0, name
    write_lines("twiddles_real.hex", ROM_RE, spec.TW_W)    # the ROM files fft_pipelined.sv reads
    write_lines("twiddles_imag.hex", ROM_IM, spec.TW_W)
    write_lines("train_signs.mem", (TRAIN < 0).astype(int), 1)    # 1 = flip sign
    print(f"FFT unit tests: no saturation; max |fixed - exact| = {worst:.2f} LSB of the 24-bit output")


def frame_case(name, n_frames, b, sigma, g, u, rng, **kw):
    bits, s = make_frames(n_frames, rng)
    codes = channel(s, b, sigma, g, u, rng, **kw)
    o = rx_fixed(codes, n_frames)
    rb = dec_to_bits(np.array(o["dec"]))
    errs = [int(np.sum(rb[f] != bits[f])) for f in range(n_frames)]
    fl = dec_to_bits(rx_float(codes.astype(float), n_frames))
    ferrs = int(np.sum(fl != bits))
    p = f"dp_{name}_"
    write_lines(p + "adc.hex", codes, 16)
    write_pairs(p + "fft.hex", o["fft_re"], o["fft_im"], spec.FFT_W)        # every symbol, bins 0..63
    write_lines(p + "shift.hex", o["shift"], 5)
    write_pairs(p + "hraw.hex", o["hraw_re"], o["hraw_im"], spec.FFT_W)   # 31 per frame, after the sign flip
    write_pairs(p + "hs.hex", o["hs_re"], o["hs_im"], spec.FFT_W)       # 31 per frame, after smoothing
    write_pairs(p + "h.hex", o["h_re"], o["h_im"], spec.EQ_W)               # 31 per frame
    write_lines(p + "p.hex", o["p"], 32)
    write_lines(p + "thr.hex", o["thr"], 32)
    write_pairs(p + "z.hex", o["z_re"], o["z_im"], 40)                      # 48 x 31 per frame
    rbits = rb.reshape(-1, 4)
    write_lines(p + "bits.hex", rbits[:, 0] << 3 | rbits[:, 1] << 2 | rbits[:, 2] << 1 | rbits[:, 3], 4)
    tb = bits.reshape(-1, 4)
    write_lines(p + "txbits.hex", tb[:, 0] << 3 | tb[:, 1] << 2 | tb[:, 2] << 1 | tb[:, 3], 4)
    write_lines(p + "errors.hex", errs, 16)
    with open(OUT / (p + "evm.hex"), "w") as f:
        for q, ss, es in zip(o["q"], o["ss"], o["es"]):
            f.write(f"{q:02X} {ss & (2**64-1):016X} {es & (2**64-1):016X}\n")
    snr_est = [10 * math.log10(ss / es) if es > 0 else float("inf") for ss, es in zip(o["ss"], o["es"])]
    nb = bits.size
    print(f"{name:6s}: {n_frames} frames, fixed BER {sum(errs)/nb:.2e}, float BER {ferrs/nb:.2e}, "
          f"FFT saturations {o['fft_sat']}, block shifts {sorted(set(o['shift']))}, "
          f"EVM-SNR {np.mean(snr_est):.1f} dB")
    return dict(case=name, frames=n_frames, ber_fixed=sum(errs) / nb, ber_float=ferrs / nb,
                fft_sat=o["fft_sat"], snr_est_db=float(np.mean(snr_est)))


def eq9_snr(b, sigma, g, u, noise_var):
    from lut_gen import moments
    K, Ey, vc = moments(b, sigma)
    return (sc.R * u * g * K * sigma) ** 2 / (noise_var + (sc.R * u * g) ** 2 * vc)


def ber_sweep(rng, n_frames=200):
    """Fixed vs float BER against Eq.-(9) SNR at the weakest-signal ADC level."""
    from lut_gen import moments
    b, sigma = 1.0, 0.25                                 # negligible clipping
    sig_rms_lsb = 25.0                                   # as at the outage edge (entry 0)
    ug = sig_rms_lsb * spec.PD_LSB_A / (sc.R * sigma)
    g, u = ug, 1.0
    K, Ey, vc = moments(b, sigma)
    out = []
    for snr_db in np.arange(8, 23, 1.0):
        S = 10 ** (snr_db / 10)
        nv = (sc.R * u * g * K * sigma) ** 2 / S - (sc.R * u * g) ** 2 * vc
        bits, s = make_frames(n_frames, rng)
        codes = channel(s, b, sigma, g, u, rng, noise_var=nv)
        o = rx_fixed(codes, n_frames)
        bf = np.mean(dec_to_bits(np.array(o["dec"])) != bits)
        # float receiver on the unquantised signal
        x = np.clip(b + sigma * s, 0, sc.P_peak)
        i = sc.R * u * g * x + rng.normal(0, math.sqrt(nv), x.shape)
        bfl = np.mean(dec_to_bits(rx_float(i, n_frames)) != bits)
        es_n0 = S * N / 62
        theory = 0.75 * 0.5 * math.erfc(math.sqrt(es_n0 / 5) / math.sqrt(2))
        out.append(dict(snr_db=float(snr_db), ber_fixed=float(bf), ber_float=float(bfl),
                        ber_theory=theory))
        print(f"  SNR {snr_db:4.1f} dB: fixed {bf:.2e}  float {bfl:.2e}  theory {theory:.2e}")
    return out


def plot_ber(rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    x = [r["snr_db"] for r in rows]
    fig, ax = plt.subplots(figsize=(3.5, 2.6))
    ax.semilogy(x, [r["ber_theory"] for r in rows], "k-", lw=1, label="theory (16-QAM)")
    ax.semilogy(x, [max(r["ber_float"], 1e-7) for r in rows], "o", ms=4, mfc="none", label="floating point")
    ax.semilogy(x, [max(r["ber_fixed"], 1e-7) for r in rows], "x", ms=4, label="fixed point (RTL model)")
    ax.axvline(10 * math.log10(sc.S), color="gray", ls=":", lw=1)
    ax.set_xlabel("SNR from Eq. (9) (dB)")
    ax.set_ylabel("BER")
    ax.set_ylim(1e-6, 0.5)
    ax.grid(True, which="both", lw=0.3)
    ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(RES / "fig_ber_fixed_float.pdf")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    RES.mkdir(exist_ok=True)
    rng = np.random.default_rng(2612)
    fft_unit_vectors(rng)
    from lut_gen import build
    _, rows = build()
    e0, e8, e13 = rows[0], rows[8], rows[13]
    g_db = lambda r, extra=0.0: 10 ** ((r["edge_used_db"] + extra) / 10)
    res = [
        frame_case("strong", 2, e13["b"], e13["sigma"], g_db(e13, 2.0), 1 - e13["rho"], rng),
        frame_case("edge0", 2, e0["b"], e0["sigma"], g_db(e0), 1 - e0["rho"], rng),
        frame_case("edge8", 2, e8["b"], e8["sigma"], g_db(e8), 1 - e8["rho"], rng),
        frame_case("clip", 2, 1.6, 0.6, g_db(e8), 1 - e8["rho"], rng),
        frame_case("lpf", 2, e8["b"], e8["sigma"], g_db(e8, 3.0), 1 - e8["rho"], rng, pd_bw=8e6),
        # near-full-scale ADC input (about 4800 LSB rms), so the per-frame block shift is 1
        frame_case("big", 2, 1.0, 0.3, 4800 * spec.PD_LSB_A / (sc.R * 0.3), 1.0, rng),
    ]
    print("Operating points (each table entry at its own lower edge, 100 frames):")
    ops = []
    for r in rows:
        bits, s = make_frames(100, rng)
        codes = channel(s, r["b"], r["sigma"], g_db(r), 1 - r["rho"], rng)
        o = rx_fixed(codes, 100)
        ber = float(np.mean(dec_to_bits(np.array(o["dec"])) != bits))
        ops.append(dict(k=r["k"], ber_fixed=ber, fft_sat=o["fft_sat"]))
        print(f"  entry {r['k']:2d}: BER {ber:.2e}, FFT saturations {o['fft_sat']}")
    print("BER sweep:")
    sweep = ber_sweep(rng)
    plot_ber(sweep)
    json.dump(dict(cases=res, operating_points=ops, sweep=sweep),
              open(RES / "dp_summary.json", "w"), indent=1)
