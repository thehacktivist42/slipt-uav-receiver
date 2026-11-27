# Frozen receiver specification (26 Nov 2026)

This is the single source of truth for the RTL. The Python golden models in this
folder (`spec.py`) use exactly these values. If you change anything here, change
`spec.py` too and rerun `python run_all.py`.

Target: **XC7A35T-1CPG236** (Artix-7, speed grade −1), Vivado behavioural simulation
plus out-of-context synthesis and implementation. No board, no pins.

## 1. Clocks, rates, frame

| Item | Value | Note |
|---|---|---|
| System clock | 100 MHz, one domain | one `create_clock -period 10` |
| Sample rate | 20 MS/s | sample-enable pulse every 5 clocks |
| Occupied band | 0–10 MHz | real DCO-OFDM; noise bandwidth B/2 = 10 MHz in paper Eq. (9) |
| FFT | 64 points, radix-2 DIF, single-path delay feedback | the `fft_top` core of the fft-fpga repository, unchanged: `WIDTH=64, IN_WIDTH=24, TWIDDLE_WIDTH=16` |
| Cyclic prefix | 16 samples | symbol = 80 samples = 4 µs |
| Subcarriers | 1–31 data, 33–63 mirrors, 0 and 32 empty | Hermitian symmetry |
| Modulation | 16-QAM, Gray, levels ±1, ±3 times A = 1/√10 | |
| Frame | preamble + training + 48 data symbols = 50 symbols = 4000 samples = 200 µs | 5 frames per 1 ms window, exactly |
| Preamble | BPSK ±√2 on even subcarriers 2–30 (two equal halves) | only needed for the Schmidl–Cox stretch goal; the baseline receiver skips it |
| Training | BPSK ±1 on subcarriers 1–31, signs in `train_signs.mem` (1 = minus) | |
| Frame timing | given by the testbench (frames aligned) | Schmidl–Cox is a stretch goal |
| Data rate of the modem | 31 × 4 bit / 4 µs = 31 Mb/s raw; 29.76 Mb/s after preamble and training | not the 50 Mb/s rate bound of Section IV |

## 2. Inputs

| Input | Format | Scale |
|---|---|---|
| PD samples | 16-bit two's complement, 20 MS/s | 1 LSB = 2⁻²⁶ A = 14.9 nA; full scale ±488 µA |
| PV current | 24-bit unsigned, one value per 1 ms (valid at the end of each window) | 1 LSB = 2⁻²⁸ A = 3.73 nA; full scale 62.5 mA |

Both responsivities are 0.5 A/W, so P_r = (I_PV + I_PD)/0.5. The PD ADC is 16 bits (not
12) so that its quantisation noise adds only about 0.02 dB to the thermal noise at the outage edge
(a 12- or 14-bit ADC at this full scale would add 3.9 or 0.4 dB).

## 3. Controller path (one decision per 1 ms = 100 000 clocks)

| Block | Operation | Width |
|---|---|---|
| 1 DC accumulator | ACC = Σ of the 20 000 PD samples of the window | 31-bit signed |
| 2 Power estimate | P_sum = PV × 20000 + (ACC << 2); if < 0 then 0; saturate at 2⁴⁰−1 | 40-bit unsigned |
| 3 Log unit | e = position of the leading one; m = next 5 bits; L = e·2¹⁶ + LOGTAB[m], LOGTAB[m] = ⌊log₂(1+m/32)·2¹⁶⌋; P_sum = 0 sets a zero flag | L: 22-bit unsigned (Q6.16) |
| 4 Index | d = L − O[k_tx]; k_raw = (number of j with d ≥ EDGE[j]) − 1; zero flag ⇒ k_raw = −1 | d: 24-bit signed; k_raw: 5-bit signed (−1…15) |
| 5 Table | (b, σ) from entry max(k_raw, 0); ρ from entry k_ρ, or 0xFFFF if k_ρ = −1 | |
| 6 Update policy | see below | |

Physical meaning: P_r [W] = P_sum × 2⁻²⁷ / 20000, so log₂(h) = L/2¹⁶ − 27 − log₂20000 − log₂E[P_t].
O[k] = ⌈(log₂E[P_t,k] + 27 + log₂20000)·2¹⁶⌉ folds all constants into one number per entry.
Every rounding (LOGTAB floor, O ceil, EDGE ceil) makes the gain estimate err low, which is
the safe side. Log-unit error: at most 0.13 dB, always low.

**ROM files** (from `lut_gen.py`):
- `lut.mem`: 16 lines of 72 bits = {b[71:56], σ[55:40], ρ[39:24], O[23:0]}.
  b in Q1.15 W, σ in Q0.16 W, ρ in Q0.16 (fraction to the PV cell), O as above (signed, two's complement).
- `edges.mem`: 16 lines of 24-bit two's complement = log₂ of each bin's lower edge in Q7.16.
- `lut_table.csv`: the same in physical units.

**Update policy** (state: k_tx, k_ρ, counter cnt, running minimum m; reset: k_tx = 0, k_ρ = −1, cnt = 0):
1. If k_raw < k_ρ: k_ρ ← k_raw, cnt ← 0, strobe ρ (go down at once: protects the rate).
2. Else if k_raw > k_ρ: m ← k_raw if cnt = 0, else min(m, k_raw); cnt ← cnt + 1;
   if cnt = 30: k_ρ ← m, cnt ← 0, strobe ρ (go up only after 30 ms in a row).

   Why 30 ms: a liquid-crystal variable splitter (e.g. Thorlabs LCC1513-B, 650–1050 nm) switches
   in 0.69 ms one way and 28 ms the other (typical, 25 °C). It is mounted so the fast direction
   sends more light to the photodiode, which is the move that protects the rate and is made at once.
3. Else: cnt ← 0.
4. k_tx ← max(k_raw, 0); (b, σ) are output every ms.

The table's ρ never decreases with k, so holding an older (lower) k_ρ while (b, σ)
follow k_tx is always feasible. During outage (k_ρ = −1) the transmitter uses entry 0 and
all light goes to the PV cell. Timing convention: a command decided at the end of ms t
applies to the whole of ms t+1 (the RF delay and splitter settling are outside the RTL).

## 4. Data path

| Block | Operation | Width |
|---|---|---|
| 3 CP removal / FSM | drop samples 0–15 of each 80; symbol 0 = preamble (skip), 1 = training, 2–49 = data | |
| 4 FFT input | x = ADC code sign-extended to 24 bits, imaginary part 0; each symbol's 64 samples are sent as one burst on 64 consecutive clocks, starting when the free-running 6-bit `sample_count` is 0 | 24-bit signed |
| 4 FFT stage (×6) | a' = a+b; b' = ((a−b)·W + 2¹⁴) >>> 15 per real/imag part (`stage.sv`, `complex_multiply.sv`); no scaling, no saturation needed: \|output\| ≤ 64·2¹⁵ = 2²¹ | data 24-bit, W 16-bit Q1.15 from the 16-entry quarter-wave ROM `twiddles_real.hex`/`twiddles_imag.hex` (1.0 stored as 32767; index k ≥ 16 uses (im, −re) of entry k−16) |
| 5 Reorder | output of stage 6 is bit-reversed; vectors are given in both orders | |
| 6 Channel estimate | H_k = Y_k on the training symbol, sign flipped where `train_signs` = 1; then [1 2 1]/4 smoothing across k: (H_{k−1}+2H_k+H_{k+1}+2)>>2, ends (H₁+H₂+1)>>1 and (H₃₀+H₃₁+1)>>1 | 24-bit |
| 6 Block shift | s = max(0, bitlen(max over k of \|Re H\|, \|Im H\|) − 15); H18 = round(H >> s); the data Y of the same frame also >> s with rounding; saturate to 18 bits | 18-bit, s: 5-bit |
| 7 Equaliser | Z = Y18 · conj(H18): Zr = YrHr + YiHi, Zi = YiHr − YrHi | 37-bit (vectors use 40) |
| 8 Slicer | P = Hr²+Hi²; T = (P·41449 + 2¹⁵)>>16 (= 2A·P); per axis z: z ≥ 0 → (z ≥ T ? +3 : +1), z < 0 → (z < −T ? −3 : −1); Gray pair per axis: −3→00, −1→01, +1→11, +3→10; output nibble: bits 3:2 = in-phase pair, bits 1:0 = quadrature pair | P 32-bit |
| 9 Error counter | bit errors per frame against the sent bits | 16-bit |
| 11 EVM / SNR | Ẑ = (P·a·20724 + 2¹⁵)>>16 per axis; e = Z − Ẑ; q = max(0, bitlen(max P) − 20); SS += ((Ẑ+r)>>q)², ES += ((e+r)>>q)² per frame (r = rounding half, none if q = 0); SNR = SS/ES | 64-bit |

Rounding everywhere: add half an LSB, then arithmetic shift right ("round half up").
Saturate, never wrap, in the blocks after the FFT. The FFT itself cannot overflow with these widths (the golden model checks this; every case has zero).

## 5. Results the golden model already gives (for the paper)

- Log unit: error ≤ 0.13 dB, always low.
- Controller, closed loop on held-out test flight 96 (40 s, 1 ms decisions): no rate violations,
  95.8 % of the optimal harvested energy while linked, 8 ρ updates; 30 ms of outage at start-up (the hold-off).
- Scripted ramp/step/dip: the rate is missed only in the first millisecond after the channel
  falls across a bin edge (the one-decision lag): 19/375, 0/60 and 1/40 linked ms.
- The 10 ms `chain` case is shorter than the hold-off, so in it ρ only moves down; the ρ up-moves
  are tested by the `ctrl_ramp`, `ctrl_step` and `ctrl_dip` cases.
- Data path: fixed-point and floating-point BER agree within Monte-Carlo noise (8–22 dB);
  the one-symbol, smoothed channel estimate costs about 1.5 dB against perfect channel knowledge;
  BER at the design SNR of 14.9 dB is about 1 × 10⁻², so the 31 Mb/s modem needs FEC or margin.
- FFT unit tests: no overflow; largest difference from the exact DFT 64 LSB of a full scale of 2²¹
  (mostly from storing 1.0 as 32767).
- Checked on 27 Nov: `fft_pipelined.sv` from fft-fpga, simulated in Icarus Verilog at N = 64 on six
  test symbols sent as bursts with idle gaps between them, gives exactly the golden-model output
  (384 of 384 values, in bit-reversed order).
- The `dp_big` case drives the ADC near full scale, so the per-frame block shift is 1; the other
  cases have shift 0.
