# Smog-aware SLIPT receiver for UAVs (BITS Pilani SOP)

Ground-to-UAV simultaneous lightwave information and power transfer (SLIPT) through Delhi smog:
a PM2.5- and humidity-dependent channel model fitted to four winters of airport data, a
rate-constrained choice of transmitter bias, modulation depth and PV/photodiode split, a 16-entry
lookup-table controller, and an FPGA receiver for the Artix-7 XC7A35T.

| Folder | Contents |
|---|---|
| `paper/` | LaTeX source and PDF of the paper |
| `docs/RTL_PLAN.md` | every RTL module, step by step, with the Verilog features each needs |
| `golden/` | **`SPEC.md` (frozen receiver spec)**, bit-exact Python golden models, ROM files and test vectors |
| `rtl/` | RTL. `rtl/fft/` and `rtl/common/memory_bank.sv` come from [fft-fpga](https://github.com/thehacktivist42/fft-fpga); the other files are placeholders still to be written |
| `tb/` | testbenches (placeholders; `fft-test.sv` from fft-fpga as a starting point) |
| `constraints/` | 100 MHz clock constraint |
| `v2/`, `v3/` | MATLAB flight simulators and Python controller benchmarks (Scenarios I–III) |
| `v3/analysis/` | DCO-OFDM split optimisation (`split_check.py`) and its figure |
| `validation/` | fit and test of the smog model on Delhi METAR and CPCB data (raw data not included) |

## Reproduce

```
# simulators (MATLAB or Octave): regenerate the datasets that are not in the repository
cd v2/MATLAB && generate_dataset            # -> v2/data/dataset.csv
# golden models and test vectors (Python 3, numpy, scipy, pandas, matplotlib)
cd golden && python run_all.py
```

## RTL status

| Block | Status |
|---|---|
| 64-point FFT (`rtl/fft/`, reused) | matches the golden model bit for bit at N = 64 (Icarus Verilog, 27 Nov 2026) |
| Controller path | to do |
| Data path around the FFT | to do |
| Top level, synthesis, reports | to do |
