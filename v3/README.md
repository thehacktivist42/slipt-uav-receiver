# v3 — Anticipating fast fades: can the SNN beat the predictors?

v2 showed the SNN can't beat a 16-entry lookup table when the channel changes slowly. v3 gives it a task where anticipation matters. v2 is untouched; this folder is a separate branch of the code.

## What's new

- **Fast optical fading, modelled at 1 ms resolution:**
  - **Pointing jitter, the dominant fade.** Residual beam-pointing error from UAV hover/vibration and tracking lag is a damped oscillator (1–5 Hz, damping 0.1–0.4, 0.1–0.6 mrad per axis). It moves the spot across a beam about 1 m wide, and the loss is exp(−2r²/w²), so the worst fades are deep (around −20 dB).
  - **Turbulence, minor.** Log-normal scintillation from the Rytov variance (Cn² = 5·10⁻¹⁵ to 5·10⁻¹⁴), with time correlation √(L/k)/v⊥ and aperture averaging. The 11 cm receiver averages most of it out (fades ≤ about 1.5 dB), which is why pointing jitter dominates.
  - **Slow part.** Geometry, smog and humidity follow the v2 model, interpolated across each 2 s snapshot.
- **The decision must anticipate.** ρ is chosen at instant n from measurements up to n − 1 and takes effect at n + 10 ms (`P.horizon`), the switching time of a liquid-crystal variable beam splitter. Check this against the datasheet of the actual part you'd use. Targets and scoring use the true power at n + 10 ms.
- **7 inputs** (4-bit TTFS each):
  - received power 1 ms ago;
  - how much the power changed over the last 2, 4, 8 and 16 ms;
  - the quadrant-photodiode spot offset in x and y, in beam radii.
- **SNN: 7 → 32 → 16 → 1**, same TTFS/integer design as v2.
- **Baselines** (all see the same 7 quantities, at full precision unless stated):
  - act on the last reading (full precision, and a 4-bit 16-entry table);
  - a linear predictor of the power 10 ms ahead (8 terms, an AR-style model with the QPD offset);
  - a quadratic predictor (36 terms; it can represent the exp(−2r²/w²) physics);
  - a non-spiking MLP of the same size (7-32-16-1).

  Predictors are fitted on train flights with a safety margin; the MLP's loss weight is chosen on validation.

## Run order

MATLAB (from `MATLAB/`): `generate_dataset_v3` writes `data/params.json` and `data/dataset_v3.csv` (about 2 minutes).

Python (from `Python/`):
1. `python sweep_asym.py` — picks the loss weight on validation, then trains the final 7-32-16-1 SNN
2. `python quantize.py` — bit-width sweep, golden files, op counts
3. `python verify_golden.py` — must print 0 mismatches
4. `python benchmark.py` — `results/benchmark_v3.{md,csv}` and `results/fig_benchmark_v3.pdf`

Not carried over from v2: ANFIS, the staleness scripts and the v2 benchmark. The v2 slow-physics functions are reused unchanged.

## Result of the workspace run (22 test snapshots; yours will differ slightly)

| Policy | Energy (% of oracle) | Avoidable outage (%) | Cost per inference |
|---|---|---|---|
| Last reading, full precision | 98.8 ± 1.2 | 1.57 ± 1.60 | 1 LUT + 1 divide |
| Last reading, 4-bit (16-entry LUT) | 97.7 ± 2.2 | 1.33 ± 1.46 | 1 table read |
| Linear predictor | 99.0 ± 0.9 | 1.33 ± 1.47 | 8 MACs |
| Quadratic predictor | 99.0 ± 0.9 | 1.29 ± 1.34 | 64 MACs |
| MLP 7-32-16-1 (FP32) | 94.3 ± 4.4 | 0.42 ± 0.49 | 752 FP32 MACs |
| SNN integer (8-bit weights, 10-bit membranes) | 70.3 ± 12.8 | 0.33 ± 0.34 | ~541 event adds + 960 shift-subs + 960 compares |

How well each method predicts the received power 10 ms ahead (RMSE): last reading 0.95 dB, linear 0.86 dB, quadratic 0.85 dB.

**Conclusion: anticipation is worth only about 1 % here, and the SNN loses again.** Even with fast pointing-jitter fades and a 10 ms actuator delay, just acting on the last reading already gets 98.8 % of the oracle's energy. A perfect predictor could gain only about 1.2 points of energy and 1.6 points of outage. The jitter's random kicks inside each 10 ms window are not predictable from the past, so the best predictors improve the power estimate by only about 0.1 dB.

The SNN sits at the cautious end (lowest outage, much lower energy). It also trails a same-size floating-point MLP, so its 4-bit TTFS inputs and spiking training cost accuracy on top of that.

On this test split, half the instants are unavoidable optical outages (51 %, versus 25 % across all snapshots), which is why the confidence intervals are wide.

The integer model matches the golden files on 3000 of 3000 vectors.
