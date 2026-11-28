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
| `rtl/` | RTL (see below). `rtl/fft/` and `rtl/common/memory_bank.sv` come from [fft-fpga](https://github.com/thehacktivist42/fft-fpga) |
| `tb/` | self-checking testbenches (`fft-test.sv` is the original fft-fpga bench, kept for reference) |
| `constraints/` | 100 MHz clock constraint (`timing.xdc` from fft-fpga) |
| `vivado/` | `create_project.tcl`: Vivado project, simulation helpers |
| `sim/` | `run_icarus.sh`: all testbenches in Icarus Verilog |
| `reports/` | Vivado utilisation, timing and power reports |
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

## RTL

| Folder | Contents |
|---|---|
| `rtl/fft/` | the 64-point SDF FFT of fft-fpga, **unchanged** (`fft_pipelined.sv` + `submodules/`, same layout as fft-fpga) |
| `rtl/common/` | package, sample strobe, 1 ms timer, leading-one detector, `memory_bank.sv` (fft-fpga, unchanged) |
| `rtl/controller/` | DC sum, power estimate, log unit, gain index, 16-entry table, update policy |
| `rtl/datapath/` | CP removal, symbol buffer, FFT reorder, channel estimate, equaliser, slicer, error counter, EVM |
| `rtl/top/` | `slipt_rx_top` |
| `rtl/mem/` | ROM contents (copied from `golden/vectors/`) |
| `tb/` | self-checking testbenches; `tb_cases.sv` has one simulation top per golden case |

### Simulate

**Vivado** (2020.2 or later):
```
cd vivado
vivado -mode tcl -source create_project.tcl     # or: source create_project.tcl in the Tcl console
run_all_tbs                                       # or: run_tb tb_ctrl_flight
```
Every bench prints `PASS ...` with zero mismatches, or stops at the first mismatch with `FAIL`.

**Icarus Verilog** (12 or later): `./sim/run_icarus.sh`

### Status (27 Nov 2026)

All 18 testbench tops pass in Icarus Verilog 12, bit-exact against the golden models:

| Bench | Checks | Result |
|---|---|---|
| `tb_dc_accumulator` | 3 window sums | pass |
| `tb_log2_unit` | 414 values | pass |
| `tb_ctrl_step / dip / ramp / flight` | every stage of 90 / 70 / 480 / 40 000 decisions | pass; 8 clocks from `acc_valid` to the new command |
| `tb_fft_*` (5 cases) | 64 outputs each | pass |
| `tb_dp_*` (6 cases) | 6400 FFT outputs, channel estimate, 2976 Z values and decisions, errors and EVM per frame | pass |
| `tb_chain` | 10 windows, 74 400 decisions, 50 frames | pass; 9 clocks from the last sample of a window to the command |

Vivado 2026.2, out of context on the XC7A35T-1CPG236 at 100 MHz (reports in `reports/`):

| Result | Value |
|---|---|
| Worst setup / hold slack | 0.571 ns / 0.070 ns (all constraints met; about 106 MHz maximum) |
| LUTs / FFs | 7207 (34.7 %) / 5851 (14.1 %) |
| Block RAM / DSP48E1 | 3 RAMB18 (3 %) / 46 (51.1 %) |
| Power (default activity) | 0.266 W total, 0.197 W dynamic |

The Vivado simulator was not used: under the 2026.2 licence it stops with a missing `simulation`
licence feature. All benches were run in Icarus Verilog instead.
