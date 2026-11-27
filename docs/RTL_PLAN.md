# RTL plan: every module, step by step

> **Status, 27 Nov 2026:** all modules are written and pass their testbenches in Icarus Verilog
> (see the README). Two changes from the plan below: the FFT reorder is a new module,
> `rtl/datapath/fft_reorder.sv`, so fft-fpga's `output_formatter.sv` stays unchanged and unused;
> and the FFT files keep fft-fpga's layout (`rtl/fft/submodules/`), so their `` `include`` paths
> work without edits. New modules use synchronous reset; the FFT keeps its asynchronous reset.

This is the build list for the FPGA receiver of the paper. `golden/SPEC.md` is the
specification (word lengths, rounding, file formats); this file says **how to build each module,
in which order, and which Verilog/SystemVerilog features each one needs**. Every module has a
golden vector set in `golden/vectors/`, and a module is done only when its testbench reports
zero mismatches.

Target: XC7A35T-1CPG236, one 100 MHz clock, Vivado behavioural simulation, then out-of-context
synthesis and implementation.

## 0. Overview

```
                   ┌──────────────────── data path ──────────────────────────────────────────┐
pd_sample ─┬──▶ frame_sync ─▶ symbol_buffer ─▶ fft_top ─▶ output_formatter ─┬─▶ chan_est ──┐ │
(16 b,     │    (CP removal,   (2×64 ping-pong, (reused,    (bit-reverse     │  (training)   │ │
 20 MS/s)  │     symbol tags)   bursts at 100 MHz) 64-point)  → natural order)└─▶ equalizer ◀─┘ │
           │                                                                    ─▶ qam_slicer   │
           │                                                                    ─▶ ber_counter  │
           │                                                                    ─▶ evm_acc      │
           │       └────────────────────────────────────────────────────────────────────────────┘
           │       ┌──────────────── controller path (one decision per 1 ms) ──────────────────┐
           └──▶ dc_accumulator ─▶ power_sum ─▶ log2_unit ─▶ gain_index ─▶ update_policy ─▶ (b, σ, ρ)
pv_code (24 b) ─────────────────────▲                          ▲   lut_rom ◀──┘
                                                                └─ edges ROM
common: slipt_pkg, sample_enable, ms_timer, lod (leading-one detector), memory_bank
```

Build order (as in the week plan): common blocks → controller path → its synthesis (the
minimum hardware result) → FFT check at N = 64 → data path → top level → reports.

| # | Module | Folder | New or reused | Golden vectors |
|---|---|---|---|---|
| 1 | `slipt_pkg` | rtl/common | new | – |
| 2 | `sample_enable` | rtl/common | new | (checked inside other benches) |
| 3 | `ms_timer` | rtl/common | new | (checked by `tb_chain`) |
| 4 | `lod` | rtl/common | new | (checked by `tb_log2_unit`) |
| 5 | `memory_bank` | rtl/common | **reused** from fft-fpga | – |
| 6 | `dc_accumulator` | rtl/controller | new | `dcacc_in/out` |
| 7 | `power_sum` | rtl/controller | new | `ctrl_*_acc, _pv → _psum` |
| 8 | `log2_unit` | rtl/controller | new | `log_in/out`, `ctrl_*_L` |
| 9 | `lut_rom` | rtl/controller | new | `lut.mem` |
| 10 | `gain_index` | rtl/controller | new | `ctrl_*_d, _k_raw` |
| 11 | `update_policy` | rtl/controller | new | `ctrl_*_b_code, _sigma_code, _rho_code, _rho_upd` |
| 12 | `controller_top` | rtl/controller | new | `ctrl_ramp/step/dip/flight` |
| 13 | `fft_top` + `stage`, `stage_trivial`, `buffer`, `add_sub`, `complex_multiply`, `twiddle_factors` | rtl/fft | **reused unchanged** | `fft_*` |
| 14 | `output_formatter` | rtl/fft | **reused, two fixes** | `fft_*_out` |
| 15 | `frame_sync` | rtl/datapath | new | (checked by `tb_datapath`) |
| 16 | `symbol_buffer` | rtl/datapath | new | `dp_*_fft` (via the FFT) |
| 17 | `chan_est` | rtl/datapath | new | `dp_*_hraw, _hs, _shift, _h, _p, _thr` |
| 18 | `equalizer` | rtl/datapath | new | `dp_*_z` |
| 19 | `qam_slicer` | rtl/datapath | new | `dp_*_bits` |
| 20 | `ber_counter` | rtl/datapath | new | `dp_*_errors` |
| 21 | `evm_acc` | rtl/datapath | new (optional) | `dp_*_evm` |
| 22 | `datapath_top` | rtl/datapath | new | `dp_strong/edge0/edge8/clip/lpf/big` |
| 23 | `slipt_rx_top` | rtl/top | new | `chain_*` |
| T | `tb_utils.svh` and six testbenches | tb | new (`fft-test.sv` reused as a starting point) | all |

## 1. Conventions for every module

- **One clock, one reset.** `clk` (100 MHz) and active-low `rst_n`. Use synchronous reset in new
  code (`if (!rst_n)` inside `always_ff @(posedge clk)`), except for RAM/ROM arrays and shift
  registers that must map to LUT-RAM/SRL, which get no reset (as `fft_pipelined.sv` already does).
  The reused FFT files use asynchronous reset; leave them as they are.
- **Handshake.** Data move with a `*_valid` strobe (one clock wide per item). Sample-rate signals
  move on `sample_en`; everything after the FFT runs at the full clock with `valid`.
- **Arithmetic.** Declare signed signals with `logic signed [W-1:0]`; cast with `$signed()` when
  mixing. Right shifts of signed values use `>>>`. Rounding is always *add half an LSB, then
  `>>>`*; narrowing is always saturation (use the `sat` function from `slipt_pkg`), never wrap.
- **Multipliers.** Write `a * b` with registered inputs and a registered output so Vivado puts it
  in a DSP48E1 (25 × 18). Keep one operand ≤ 18 bits and the other ≤ 25 bits.
- **ROMs.** Declare `logic [W-1:0] rom [0:D-1];` and load with `initial $readmemh("file", rom);`.
  Small ROMs read combinationally become LUTs (`(* rom_style = "distributed" *)`).
- **Files.** One module per file, file name = module name, `` `timescale 1ns/1ps `` at the top.
  Do not use `` `include `` for RTL in Vivado; add all files to the project instead (the reused
  FFT files use `` `include `` with guards; that is fine in simulation, but in a Vivado project
  either keep the guards or remove the includes and add the files).

## 2. Common blocks

### 2.1 `slipt_pkg` (package) — `rtl/common/slipt_pkg.sv`
Holds every constant of SPEC.md so no module hard-codes a number.
1. `package slipt_pkg; ... endpackage`.
2. `localparam int` for: `CLK_PER_SAMPLE = 5`, `N_FFT = 64`, `N_CP = 16`, `N_SYM = 80`,
   `SYMS_PER_FRAME = 50`, `N_DATA_SC = 31`, `WINDOW = 20000`, `HOLD_MS = 30`, `N_ENTRIES = 16`,
   widths `PD_W = 16`, `PV_W = 24`, `ACC_W = 31`, `PSUM_W = 40`, `L_W = 22`, `D_W = 24`,
   `FFT_W = 24`, `TW_W = 16`, `EQ_W = 18`, `SLICE_C = 41449`, `CA = 20724`.
3. Functions (`function automatic`):
   - `round_shift(x, s)`: returns `(x + (1 <<< (s-1))) >>> s` for `s ≥ 1`, `x` for `s = 0`.
   - `sat(x, W)`: clamp a wide signed value to W bits. Write width-specific versions
     (`sat18`, `sat24`) if your simulator dislikes parameterised widths in functions.
4. `typedef enum logic [1:0] {SYM_PRE, SYM_TRAIN, SYM_DATA} sym_type_t;`
5. Every new module: `import slipt_pkg::*;` after the module header.

Features: `package`, `localparam int`, `function automatic`, `typedef enum`, `import`.

### 2.2 `sample_enable` — `rtl/common/sample_enable.sv`
One-clock pulse every 5 clocks (20 MS/s at 100 MHz).
1. A 3-bit counter 0…4 that wraps.
2. `sample_en = (cnt == 4)`, registered.
3. In simulation the testbench may drive `pd_sample` on this pulse; in hardware it would be the
   ADC data-ready strobe.

Features: `always_ff`, a counter with wrap, a registered output.

### 2.3 `ms_timer` — `rtl/common/ms_timer.sv`
Marks the end of each 1 ms window (20 000 samples). Windows start at the first `frame_start`, so
each window holds exactly 5 frames.
1. Inputs `sample_en`, `frame_start`; output `window_end` (one clock, on the 20 000th sample).
2. A 15-bit counter, cleared and armed by the first `frame_start`, counting `sample_en`.
3. When the counter reaches 19 999 on a `sample_en`: pulse `window_end`, reset the counter to 0.
4. An `armed` flag so nothing counts before the first frame.

Features: `always_ff`, compare-and-wrap counter, a flag register.

### 2.4 `lod` (leading-one detector) — `rtl/common/lod.sv`
Gives the position of the highest set bit. Used by `log2_unit` (40-bit input) and twice in the data
path (`chan_est` block shift, `evm_acc` shift), so make the width a parameter.
1. `parameter int W = 40`; input `x[W-1:0]`; outputs `pos[$clog2(W)-1:0]`, `zero`.
2. `always_comb`: loop `for (int i = 0; i < W; i++) if (x[i]) pos = i;` (the last hit wins, so it
   is the highest bit) and `zero = (x == '0)`.
3. Vivado turns the loop into a priority encoder. At 40 bits it meets 100 MHz; if timing fails
   later, register the input and output.
4. "bitlen(m)" in SPEC.md is `pos + 1` (and 0 when `zero`).

Features: `parameter`, `$clog2`, `always_comb` with a `for` loop, combinational priority logic.

### 2.5 `memory_bank` — reused from fft-fpga (`rtl/common/memory_bank.sv`)
A dual-port RAM holding complex words (`in_real`/`in_imag`, `IN_WIDTH` bits each, `BANK_DEPTH`
deep). Writes on `we`; the read is **registered**: data appear one clock after `re` and `raddr`.
Use it inside `symbol_buffer` (imaginary part unused, or set `IN_WIDTH = 16` and ignore it) and
`chan_est`. Nothing to change.

## 3. Controller path (build first)

All five blocks run once per window, so they can be a simple chain of registers with a `valid`
bit travelling along. Latency is a few clocks out of 100 000, so do not pipeline for speed.

### 3.1 `dc_accumulator` — `rtl/controller/dc_accumulator.sv`
1. Inputs `sample_en`, `pd_sample` (signed 16), `window_end`; outputs `acc` (signed 31), `acc_valid`.
2. On every `sample_en`, `acc_r <= acc_r + $signed(pd_sample)` (sign-extend to 31 bits).
3. On the `sample_en` that is also `window_end`: output `acc = acc_r + pd_sample` (include the last
   sample), raise `acc_valid` for one clock, and clear `acc_r` to 0.
4. **Test** `tb_dc_accumulator`: `dcacc_in.hex` (60 000 samples), expect `dcacc_out.hex` (3 sums).

Features: signed sign-extension, accumulate, conditional clear.

### 3.2 `power_sum` — `rtl/controller/power_sum.sv`
`P_sum = PV × 20000 + (ACC << 2)`, clamped to 0 … 2⁴⁰−1.
1. Inputs `acc` (signed 31), `pv` (unsigned 24), `in_valid`; outputs `psum` (unsigned 40), `out_valid`.
2. Multiply by the constant 20000: either `pv * 20000` (Vivado makes a DSP or shift-adds) or the
   explicit sum `(pv<<14)+(pv<<11)+(pv<<10)+(pv<<9)+(pv<<5)`, since 20000 = 16384+2048+1024+512+32.
3. Add `$signed({acc, 2'b00})` in a 42-bit signed sum.
4. Clamp: negative → 0; above 2⁴⁰−1 → 2⁴⁰−1. Register the result and `out_valid`.
5. **Test**: in `tb_controller`, compare `psum` with `ctrl_*_psum.hex`.

Features: constant multiplication, mixed signed/unsigned (`$signed({1'b0, pv})`), clamping.

### 3.3 `log2_unit` — `rtl/controller/log2_unit.sv`
`L = floor(log₂ P_sum)` in Q6.16.
1. Input `psum` (40), `in_valid`; outputs `L` (22), `zero`, `out_valid`.
2. `lod #(.W(40))` gives `e` (6 bits) and `zero`.
3. Normalise: `norm = psum << (39 - e)`, so the leading one is at bit 39 (a barrel shifter;
   write it as one `<<` with a variable amount).
4. `m = norm[38:34]` (the next five bits).
5. A 32-entry ROM `LOGTAB[m] = floor(log₂(1+m/32)·2¹⁶)`, loaded with `$readmemh` from
   `golden/vectors/logtab.mem` (written by `ctrl_model.py`).
6. `L = {e, LOGTAB[m]}`: because the table values are below 2¹⁶, `e·2¹⁶ + LOGTAB[m]` is just
   concatenation.
7. Register `L`, `zero`, `out_valid`.
8. **Test** `tb_log2_unit`: `log_in.hex` (40-bit) → `log_out.hex` = `{zero, L[21:0]}` (23 bits).

Features: instance of `lod`, variable shift, ROM with `$readmemh` (or `case`), concatenation.

### 3.4 `lut_rom` — `rtl/controller/lut_rom.sv`
The 16-entry table, read in three places at once.
1. `logic [71:0] rom [0:15]; initial $readmemh("lut.mem", rom);`
2. Three combinational read ports: index `k_o` → `O` (bits 23:0, signed); index `k_cmd` → `b`
   (71:56), `σ` (55:40); index `k_rho` → `ρ` (39:24). A distributed ROM can have many read ports.
3. Same file also holds the edges ROM, or make a second small module: `logic signed [23:0]
   edges [0:15]; $readmemh("edges.mem", edges);` and output all 16 edges as an array
   (`output logic signed [23:0] edge_o [16]`) for the comparators.
4. **Test**: covered by `tb_controller`; also print a few entries at time 0 and check them against
   `lut_table.csv`.

Features: `$readmemh`, wide packed words and bit slicing, unpacked array ports.

### 3.5 `gain_index` — `rtl/controller/gain_index.sv`
1. Inputs `L` (22), `zero`, `O` (signed 24, of the current `k_tx`), the 16 edges, `in_valid`;
   outputs `d` (signed 24), `k_raw` (signed 5, −1…15), `out_valid`.
2. `d = $signed({2'b00, L}) - O` (24-bit signed).
3. 16 comparators in an `always_comb` loop: `ge[j] = (d >= edge[j])`.
4. Because the edges increase, `ge` is a thermometer code (ones then zeros). `k_raw = popcount(ge) − 1`
   (a loop that adds the bits, or find the highest set bit with `lod`).
5. `zero` forces `k_raw = −1`.
6. Register `d`, `k_raw`, `out_valid`.
7. **Test**: `ctrl_*_d.hex`, `ctrl_*_k_raw.hex` (5-bit, −1 = `1F`).

Features: signed compare, `for` loop in `always_comb`, popcount, unpacked array input.

### 3.6 `update_policy` — `rtl/controller/update_policy.sv`
The state machine of SPEC.md §3.
1. State registers: `k_tx` (4 bits, reset 0), `k_rho` (signed 5, reset −1), `cnt` (5 bits up to 30),
   `umin` (4 bits).
2. On `in_valid` (one per window), with `k_raw`:
   - if `k_raw < k_rho`: `k_rho <= k_raw; cnt <= 0; rho_upd <= 1;`
   - else if `k_raw > k_rho`: `umin <= (cnt == 0) ? k_raw : min(umin, k_raw)`; `cnt <= cnt + 1`;
     if `cnt + 1 == HOLD_MS`: `k_rho <=` that new minimum, `cnt <= 0`, `rho_upd <= 1`.
     (Compute the new minimum in a variable first, so the same value is used for both.)
   - else `cnt <= 0`.
   - `k_tx <= (k_raw < 0) ? 0 : k_raw`.
3. Outputs, registered and valid for one clock after each update: `b_code`, `sigma_code` from
   `lut_rom` at the **new** `k_tx`; `rho_code` = `16'hFFFF` if the **new** `k_rho` is −1, else the
   table value; `cmd_valid`; `rho_upd`.
4. `k_tx` also feeds `lut_rom` port `k_o` for the next window's `O` (the **old** value is used
   for the current decision — that is automatic because it is a register).
5. Write it as one `always_ff` with a small `typedef enum` if you like (IDLE/UPDATE/OUTPUT), but
   plain registers are enough.
6. **Test**: all four `ctrl_*` cases; the `ramp` case checks hold-off and running minimum, `dip`
   checks that a short fade drops ρ at once and recovers only after 30 ms.

Features: signed compare with negative values, `min`, counters, `always_ff` FSM, optional `enum`.

### 3.7 `controller_top` — `rtl/controller/controller_top.sv`
1. Instantiate `power_sum → log2_unit → gain_index → update_policy` and `lut_rom`.
2. Inputs: `acc`, `acc_valid` (from `dc_accumulator`), `pv`. Outputs: `b_code`, `sigma_code`,
   `rho_code`, `cmd_valid`, `rho_upd`, and debug outputs `psum`, `L`, `d`, `k_raw` for the bench.
3. Keep `dc_accumulator` outside, so `tb_controller` can feed `acc` and `pv` straight from
   `ctrl_*_acc.hex` and `ctrl_*_pv.hex` (one pair per ms).
4. **Test** `tb_controller` on `ramp`, `step`, `dip`, `flight` (40 000 decisions); then
   **synthesise `controller_top` + `dc_accumulator` alone** (the cut-line result).

Features: hierarchy, named port connections, parameter passing.

## 4. Data path

Timing of one symbol (400 clocks): the last of its 80 samples arrives → the 64-sample burst goes
into the FFT within the next 64 + 64 clocks → about 90 clocks of FFT latency → 64 clocks into
the reorder RAM → 31 bins read by `chan_est` or `equalizer`. This is about 320 clocks, so each
block finishes before the next symbol needs it, and one symbol in flight at a time is enough.

### 4.1 `frame_sync` — `rtl/datapath/frame_sync.sv`
Cyclic-prefix removal and symbol labels (frames are aligned: the testbench gives `frame_start`).
1. Inputs `sample_en`, `pd_sample`, `frame_start`; outputs `wr_en`, `wr_addr` (6 bits), `wr_data`,
   `sym_type` (`sym_type_t`), `sym_done` (one clock after the 80th sample), `sym_idx` (0…49),
   `frame_done`.
2. Counter `s` = sample within symbol (0…79) and `n` = symbol within frame (0…49); both cleared
   by `frame_start` (which coincides with sample 0 of symbol 0).
3. `wr_en = sample_en && s >= 16`, `wr_addr = s − 16`.
4. `sym_type = (n == 0) ? SYM_PRE : (n == 1) ? SYM_TRAIN : SYM_DATA`.
5. `sym_done` on the sample where `s == 79`; `frame_done` when also `n == 49`.

Features: two nested counters, `enum` outputs, comparisons.

### 4.2 `symbol_buffer` — `rtl/datapath/symbol_buffer.sv`
Collects 64 samples at 20 MS/s and sends them to the FFT as one burst on 64 consecutive clocks.
1. Two 64 × 16 banks (two `memory_bank`s, or one 128-word RAM with the bank as the top address
   bit). Write side: `wr_en`, `{wbank, wr_addr}`, flip `wbank` on `sym_done`.
2. Keep a **free-running 6-bit counter** `cnt6` that increments on every clock from reset. It is
   the `sample_count` of `fft_top`, and it must never stop (the FFT's second half-outputs come out
   during the following clocks).
3. On `sym_done`, set `pending`, remember the bank and the `sym_type`/`sym_idx`/frame number.
4. Read FSM (`typedef enum {IDLE, WAIT0, BURST}`): IDLE → (pending) → WAIT0 → when `cnt6 == 63`
   → BURST for 64 clocks: read address = `cnt6`, drive `fft_in_valid = 1`, `fft_in_real =
   sign-extend(sample)` to 24 bits, `fft_in_imag = 0`.
5. Mind the RAM read latency: if the RAM read is registered, start reading one clock earlier
   (when `cnt6 == 62`) so that sample 0 is on the FFT input exactly when `cnt6 == 0`.
6. Hold the symbol's tags in a register `burst_tag` until the FFT output for that burst appears;
   since only one burst is in flight, one register is enough.
7. **Test**: inside `tb_datapath`; check that `fft_top` outputs equal `dp_*_fft.hex` after reorder.

Features: dual-bank RAM, `enum` FSM, free-running counter, sign extension `{{8{x[15]}}, x}`.

### 4.3 `fft_top` and its stages — reused unchanged (`rtl/fft/`)
1. Instantiate `fft_top #(.WIDTH(64), .IN_WIDTH(24), .TWIDDLE_WIDTH(16))`.
2. Put `twiddles_real.hex` and `twiddles_imag.hex` from `golden/vectors/` where the simulator runs
   (Vivado: add them to the simulation sources; `$readmemh` looks in the run directory).
   Do **not** use the old 32-point files from fft-fpga.
3. `sample_count` = `cnt6` from `symbol_buffer`; `in_valid` = burst valid.
4. Output: 64 values per burst, in **bit-reversed** order, tagged by `out_valid` and
   `out_sample_count`.
5. **Test** `tb_fft64` (adapt `tb/fft-test.sv`): the `fft_*_in.hex` cases → `fft_*_out_bitrev.hex`.
   This configuration was checked on 27 Nov in Icarus Verilog: 384 of 384 outputs exact, with
   idle gaps between bursts.

### 4.4 `output_formatter` (reorder) — reused with two fixes (`rtl/fft/output_formatter.sv`)
1. Keep the write side: address = `{bank, bitrev(out_sample_count)}`, write when `valid_in`.
2. **Fix 1**: remove `$isunknown(...)` from the write condition (simulation-only system function).
3. **Fix 2**: the read side free-runs once the first frame is written, so between bursts it would
   read old data. Change it to a random-access read port: `rd_addr` (6 bits) in, data out, plus a
   `bank_ready` pulse when a bank's 64th word is written. `chan_est` and `equalizer` then read
   bins 1…31 themselves.
4. Pass the burst tag (`sym_type`, `sym_idx`) along with `bank_ready`.
5. **Test**: `fft_*_out.hex` is the natural-order output.

Features: bit reversal by wiring (`generate for` that assigns reversed bits), ping-pong RAM.

### 4.5 `chan_est` — `rtl/datapath/chan_est.sv`
Runs on the training symbol only. Three passes over 31 bins (≈ 100 clocks).
1. **Pass 1 – sign flip.** For k = 1…31: read Y_k from the reorder RAM; read bit k−1 of
   `train_signs.mem` (31 × 1-bit ROM, 1 = minus); `Hraw = flip ? −Y : Y` (24-bit, re and im);
   store in a 31-entry RAM. **Check** against `dp_*_hraw.hex`.
2. **Pass 2 – smoothing.** Stream k = 1…31 with a 3-register window (H[k−1], H[k], H[k+1]):
   interior `Hs = (H[k−1] + 2H[k] + H[k+1] + 2) >>> 2`; k = 1: `(H1 + H2 + 1) >>> 1`;
   k = 31: `(H30 + H31 + 1) >>> 1`. Use 26-bit intermediates; result fits 24 bits. Store `Hs`.
   While streaming, track `m = max(|Re Hs|, |Im Hs|)`. **Check** against `dp_*_hs.hex`.
3. **Shift.** `s = max(0, bitlen(m) − 15)` with `lod #(.W(24))` (`bitlen = pos + 1`). **Check**
   `dp_*_shift.hex`.
4. **Pass 3 – scale and slicer constants.** For each k: `H18 = sat18(round_shift(Hs, s))` (re, im);
   `P = Hr18² + Hi18²` (two DSP multiplies, 32-bit unsigned); `T = (P × 41449 + 2¹⁵) >> 16` (one
   DSP multiply). Store `{H18re, H18im, P, T}` per k in a 31-entry RAM; also keep `s`, `max P` (for
   `evm_acc`) and a `ch_valid` flag for the frame. **Check** `dp_*_h.hex`, `_p.hex`, `_thr.hex`.
5. A small FSM (`IDLE, PASS1, PASS2, SHIFT, PASS3, DONE`) sequences the passes.

Features: `enum` FSM, RAM, sliding-window registers, `lod` instance, DSP multiplies, functions
`round_shift`/`sat` from the package, absolute value of signed numbers.

### 4.6 `equalizer` — `rtl/datapath/equalizer.sv`
Runs on each data symbol (48 per frame).
1. For k = 1…31: read Y_k (reorder RAM) and `{H18, T, P}` (chan_est RAM) with the same address.
2. `Y18 = sat18(round_shift(Y, s))` (re, im).
3. `Zr = Y18r·H18r + Y18i·H18i`, `Zi = Y18i·H18r − Y18r·H18i`: four 18 × 18 multiplies (37-bit
   sums). Reuse `complex_multiply.sv` only if you give it a parameter to skip its final rounding
   shift; otherwise write the four products directly (registered → one DSP each).
4. Output `Zr`, `Zi`, `T`, `P`, `k`, `valid`, with `T`/`P`/`k` delayed by the same number of
   clocks as the multiplier pipeline (a short shift register).
5. **Check** `dp_*_z.hex` (40-bit pairs; your 37-bit values sign-extended).

Features: signed multiplies inferred into DSP48E1, pipeline alignment registers.

### 4.7 `qam_slicer` — `rtl/datapath/qam_slicer.sv`
1. Per axis (`z` = Zr or Zi): `z ≥ 0 ? (z ≥ T ? +3 : +1) : (z < −T ? −3 : −1)`. Points exactly on
   a threshold go as written (z == T → +3, z == 0 → +1, z == −T → −1).
2. Gray pair: −3 → 00, −1 → 01, +1 → 11, +3 → 10. Nibble = {I pair, Q pair}.
3. Also output the levels `a`, `b` ∈ {−3, −1, 1, 3} (3-bit signed) for `evm_acc`.
4. Purely combinational plus one output register.
5. **Check** `dp_*_bits.hex` (one nibble per subcarrier, 31 per data symbol).

Features: signed compares, `case`/conditional operator, small lookup.

### 4.8 `ber_counter` — `rtl/datapath/ber_counter.sv`
1. Input: decided nibble + valid, reference nibble (from the testbench, in step) and `frame_done`.
2. `errors += popcount(nibble ^ ref)` per subcarrier (a 4-bit popcount is a 16-entry table or two
   adders).
3. At `frame_done`, output the 16-bit count with `err_valid` and clear.
4. **Check** `dp_*_errors.hex` (one per frame).

Features: XOR, popcount, accumulator, frame-boundary clear.

### 4.9 `evm_acc` (optional) — `rtl/datapath/evm_acc.sv`
1. Per frame: `q = max(0, bitlen(max P) − 20)` (from `chan_est`).
2. Per subcarrier and axis: `Ẑ = round_shift(P · a · 20724, 16)` (a ∈ ±1, ±3: P·a is a shift-add,
   then one DSP multiply), `e = Z − Ẑ`.
3. `SS += round_shift(Ẑ, q)²`, `ES += round_shift(e, q)²` (64-bit accumulators; `q = 0` means no
   shift).
4. At `frame_done` output `{q, SS, ES}`; **check** `dp_*_evm.hex`.
5. Skip it if time is short: the paper's BER does not depend on it.

Features: wide accumulators, DSP multiply, signed squaring.

### 4.10 `datapath_top` — `rtl/datapath/datapath_top.sv`
1. Wire `frame_sync → symbol_buffer → fft_top → output_formatter → {chan_est, equalizer} →
   qam_slicer → {ber_counter, evm_acc}`.
2. A small arbiter: when `output_formatter` signals a ready bank, start `chan_est` for a training
   symbol, `equalizer` for a data symbol, and ignore the preamble.
3. **Test** `tb_datapath` on all six `dp_*` cases (2 frames each, 8000 samples).

## 5. Top level — `rtl/top/slipt_rx_top.sv`
1. Instantiate `sample_enable`, `ms_timer`, `dc_accumulator`, `controller_top`, `datapath_top`.
2. Ports: `clk`, `rst_n`, `pd_sample[15:0]`, `frame_start`, `pv_code[23:0]` (sampled at
   `window_end`), `ref_nibble[3:0]` (testbench reference for the error counter); outputs: decided
   nibble + valid, error count per frame, `b_code`, `sigma_code`, `rho_code`, `cmd_valid`,
   `rho_upd`, and status registers (frame count, last `k_raw`, last SNR accumulators).
3. **Test** `tb_chain`: 200 000 samples of `chain_adc.hex`, `chain_pv.hex` per window; compare the
   10 commands (`chain_*` controller files) and the 50 frames of bits/errors.
4. Measure the decision latency: clocks from `window_end` to `cmd_valid`.

## 6. Testbenches (`tb/`)

### 6.1 `tb_utils.svh` (include file)
1. `task automatic load_hex(...)` wrappers around `$readmemh` for each width you need.
2. A comparator task: `check(name, index, got, exp)` that prints the first mismatch with index and
   both values, then `$fatal` (or `$finish`) — one bug at a time.
3. A pass/fail summary printed at the end: `PASS <bench> <n> values` only with zero mismatches.
4. Clock (`always #5 clk = ~clk;`) and reset sequence as tasks or macros.

### 6.2 The six benches
| Bench | DUT | Stimulus | Expected |
|---|---|---|---|
| `tb_dc_accumulator` | `dc_accumulator` | `dcacc_in.hex` on `sample_en`, `window_end` every 20 000 | `dcacc_out.hex` |
| `tb_log2_unit` | `log2_unit` | `log_in.hex` | `log_out.hex` |
| `tb_controller` | `controller_top` | `ctrl_<case>_acc.hex`, `_pv.hex` one pair per "window" (pulse `acc_valid` every few clocks — no need to wait 100 000 clocks) | `_psum`, `_L`, `_d`, `_k_raw`, `_b_code`, `_sigma_code`, `_rho_code`, `_rho_upd` |
| `tb_fft64` | `fft_top` (64/24/16) | `fft_<case>_in.hex` as bursts with gaps | `fft_<case>_out_bitrev.hex` |
| `tb_datapath` | `datapath_top` | `dp_<case>_adc.hex` on `sample_en`, `frame_start` every 4000 samples, `dp_<case>_txbits.hex` as reference | `dp_<case>_fft`, `_hraw`, `_hs`, `_shift`, `_h`, `_p`, `_thr`, `_z`, `_bits`, `_errors`, `_evm` |
| `tb_chain` | `slipt_rx_top` | `chain_adc.hex`, `chain_pv.hex`, `chain_txbits.hex` | `chain_*` |

Features used only in testbenches: `$readmemh`, `$fopen`/`$fwrite`/`$fclose` (logs), `$display`,
`$fatal`/`$finish`, tasks with `automatic`, `` `include ``, `initial` blocks, `repeat`, `@(posedge clk)`,
`#` delays, `$dumpfile`/`$dumpvars` (VCD for debugging). Switching activity for power comes from
Vivado (`log_saif` / `open_saif` in the simulator Tcl console), not from Verilog code.

## 7. Synthesis checklist
1. Out-of-context synthesis of `slipt_rx_top` (and `controller_top` alone first); one
   `create_clock -period 10` constraint (`constraints/timing.xdc`, without the configuration-voltage
   lines).
2. Check in `report_utilization -hierarchical` that multiplies became DSP48E1 and the 64-word RAMs
   became LUT-RAM; check in `report_timing_summary` that worst negative slack ≥ 0.
3. Save the reports in `reports/` and log every number used in the paper.

## 8. Verilog/SystemVerilog features used, in one place

| Feature | Where |
|---|---|
| `package`, `import`, `localparam int`, `function automatic`, `typedef enum` | `slipt_pkg`, all new modules |
| `always_ff @(posedge clk)` with synchronous reset | all sequential logic |
| `always_comb`, `for` loops inside it | `lod`, `gain_index`, `qam_slicer` |
| `logic signed`, `$signed`, `>>>`, sign extension by replication | arithmetic blocks |
| Inferred multipliers (`*`) with registered operands | `power_sum`, `chan_est`, `equalizer`, `evm_acc` |
| `parameter`, `$clog2`, `generate for` | `lod`, `output_formatter`, FFT |
| Memories: `logic [W-1:0] mem [0:D-1]`, `$readmemh`, `(* ram_style / rom_style *)` | ROMs, RAMs |
| Unpacked array ports | `lut_rom` (edges), FFT twiddle ROM |
| FSMs with `enum` and `case` | `symbol_buffer`, `chan_est`, `update_policy` |
| Concatenation and bit slicing | `log2_unit`, `lut_rom` |
| Testbench system tasks (`$readmemh`, `$fopen`, `$fwrite`, `$display`, `$fatal`, `$finish`, `$dumpvars`) | `tb/` |
