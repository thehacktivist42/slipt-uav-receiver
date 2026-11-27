# Golden models and test vectors for the FPGA receiver

Python models that the RTL must match bit for bit. Read `SPEC.md` first: it lists every
word length, rounding rule and file format.

```
pip install numpy scipy pandas matplotlib
python run_all.py            # rebuilds vectors/ and results/
```
Needs the rest of the repository: `../v3/analysis/split_check.py` (paper Section IV) and
`../v2/data/dataset.csv` (the simulated flights).

| Script | What it does |
|---|---|
| `spec.py` | the frozen parameters (same as SPEC.md) |
| `lut_gen.py` | 16-entry table from the Section IV optimisation → `lut.mem`, `edges.mem`, `lut_table.csv` |
| `ctrl_model.py` | controller path (blocks 1–6): DC sum, power estimate, log unit, index, table, update policy |
| `dp_model.py` | data path: transmitter, channel, fixed-point receiver (FFT, channel estimate, equaliser, slicer, EVM), floating-point receiver, BER sweep |
| `chain_model.py` | 10 ms run of both paths on the same samples (full-chain testbench) |

## Vector files (`vectors/`)

One value per line, upper-case hex, two's complement for signed values, in the order the
RTL produces them. Pairs (complex values) are one line `{re, im}`.

| Prefix | Block(s) | Lines |
|---|---|---|
| `dcacc_in/out` | 1 DC accumulator | 60 000 samples in, 3 sums out |
| `log_in/out` | 3 log unit | 414 cases; out = {zero flag, L[21:0]} |
| `ctrl_<case>_*` | 2–6 together, one line per ms | ramp 480, step 90, dip 70, flight 40 000 |
| `fft_<case>_*` | 4 FFT (+5 reorder) | impulse, tone, fullscale, dcmax, random; 64 lines each; `_out_bitrev` is the order `fft_top` produces |
| `dp_<case>_*` | 3–11 on whole frames | strong, edge0, edge8, clip, lpf, big (2 frames each) |
| `chain_*` | everything | 200 000 samples, 10 decisions, 50 frames |
| `lut.mem`, `edges.mem`, `logtab.mem`, `twiddles_real.hex`, `twiddles_imag.hex`, `train_signs.mem` | ROM contents | |

Inputs of the `ctrl_*` cases are `_acc` and `_pv`; expected outputs are `_psum`, `_L`, `_d`,
`_k_raw` (5-bit, −1 = 1F), `_b_code`, `_sigma_code`, `_rho_code`, `_rho_upd`. The `.csv` beside
them has every column in decimal, plus the true channel gain and whether the rate was met.

For the `ctrl_*` cases the PD sum of each ms is generated statistically (a Gaussian with the mean
and variance of 20 000 samples) instead of from 20 000 real samples, to keep the files small. The
block-1 test and the `chain` case use real samples.

## Results (`results/`)

- `dp_summary.json`, `fig_ber_fixed_float.pdf`: BER of the fixed-point and floating-point
  receivers and theory (paper Fig. BER).
- Controller results are printed by `ctrl_model.py` (see SPEC.md §5).
