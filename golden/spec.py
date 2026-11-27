"""spec.py -- frozen receiver parameters shared by every golden model.

Every number here is also listed in SPEC.md. Change a value only together with
SPEC.md, and regenerate every vector file afterwards (run_all.py).
"""
import math

# ---- clocks and rates ------------------------------------------------------
F_CLK = 100_000_000          # system clock (Hz), one clock domain
F_S = 20_000_000             # ADC sample rate (S/s); sample enable every 5 clocks
CLK_PER_SAMPLE = F_CLK // F_S
B_N = F_S / 2                # noise bandwidth of the real baseband signal (Hz)

# ---- OFDM ------------------------------------------------------------------
N_FFT = 64
N_CP = 16
N_SYM = N_FFT + N_CP         # 80 samples = 4 us
DATA_SC = list(range(1, 32)) # subcarriers 1..31 carry data; 33..63 are mirrors
N_DATA_SYM = 48              # data symbols per frame
# frame = preamble + training + 48 data symbols = 50 symbols = 4000 samples = 200 us
SYMS_PER_FRAME = 2 + N_DATA_SYM
SAMPLES_PER_FRAME = SYMS_PER_FRAME * N_SYM
QAM_A = 1 / math.sqrt(10)    # 16-QAM levels +-1, +-3 times A (unit average energy)

# ---- ADC inputs --------------------------------------------------------------
PD_BITS = 16                 # photodiode ADC, two's complement, 20 MS/s
PD_LSB_A = 2.0 ** -26        # 14.9 nA per LSB -> full scale +-488 uA
PV_BITS = 24                 # PV-current ADC, unsigned, one value per 1 ms
PV_LSB_A = 2.0 ** -28        # 3.73 nA per LSB -> full scale 62.5 mA

# ---- controller ----------------------------------------------------------------
WINDOW = 20_000              # PD samples per 1 ms window
ACC_BITS = 31                # signed: 20000 * 32767 < 2^30
PSUM_BITS = 40               # P_sum = PV * 20000 + ACC * 4  (unsigned after clamp)
PV_MULT = 20_000
ACC_SHIFT = 2
# P_r [W] = P_sum * 2^-27 / 20000   (valid because R_pd = R_pv = 0.5 A/W)
PSUM_TO_LOG2W = 27 + math.log2(20_000)
LOG_FRAC = 16                # log2 values are fixed point with 16 fraction bits
LOG_TABLE_BITS = 5           # 32-entry fraction table
HOLD_MS = 30                 # rho hold-off: covers the slow (28 ms) direction of an LC splitter
N_ENTRIES = 16

# ---- data-path word lengths --------------------------------------------------------
# The FFT is the SDF core of the fft-fpga repository (fft_pipelined.sv) with WIDTH=64,
# IN_WIDTH=24, TWIDDLE_WIDTH=16: no scaling between stages, a+b and (a-b)*W per stage,
# product rounded as (p + 2^14) >>> 15. Outputs are the full (unscaled) DFT, |X| <= 64*2^15 = 2^21.
FFT_W = 24                   # FFT data, signed (IN_WIDTH)
FFT_IN_SHIFT = 0             # the 16-bit ADC code is sign-extended into the 24-bit word
TW_W = 16                    # twiddles, signed Q1.15, 1.0 stored as 32767 (quarter-wave ROM)
TW_FRAC = 15
EQ_W = 18                    # H and Y after the per-frame block shift
SLICE_C = round(2 / math.sqrt(10) * 2 ** 16)   # threshold constant 2A in Q1.16


def round_shift(x, s):
    """Round half up, then arithmetic shift right by s (s >= 1). Works on numpy ints."""
    return (x + (1 << (s - 1))) >> s


def sat(x, bits):
    """Saturate a signed integer (or numpy int array) to the given width."""
    hi, lo = (1 << (bits - 1)) - 1, -(1 << (bits - 1))
    import numpy as np
    return np.clip(x, lo, hi)
