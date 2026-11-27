# v2 — Smog-aware SLIPT power splitting (fixed pipeline)

Your original files are untouched; this folder is a clean rebuild.

## What changed in the model

- **ρ is the textbook SLIPT power split, done at the UAV.** A fraction ρ of the *received* light goes to the PV cell (energy) and 1 − ρ to the data photodiode. The controller maximises harvested power subject to an optical data rate R_opt ≥ R_min (150 Mbps).
- **Closed-form optimum:** ρ* = 1 − P_ID,min / P_r,opt. If P_r,opt < P_ID,min, no split can meet the rate: this is an optical outage, so ρ* = 1 (harvest everything) and data falls back to RF. A grid search confirms the closed form to within 0.001.
- **RF (5.8 GHz, 36 dBm EIRP)** is the command-and-control fallback link. It harvests roughly 10⁻¹⁶–10⁻¹⁴ W, which the code reports honestly rather than hiding.
- **Atmosphere:**
  - Extinction is b_ext = Q_ext · f(RH) · PM2.5 + b_Rayleigh, with Q_ext ≈ 3.8 m²/g taken from Delhi winter measurements. The old β = 3 was about 300× too strong.
  - f(RH) = (1 − RH)^−0.5 models hygroscopic growth: humid air makes the particles swell and scatter more.
  - The Kim q(V) model sets the wavelength dependence.
  - Extinction is integrated along the whole beam, not just at the UAV.
- **Equations fixed:** units stated, geometric collection capped at 1, saturating PV, reference-distance RF path loss, sampled Rician fading (AR(1)), plume background level, and a drifting plume.
- **Data and controller inputs:**
  - 150 randomised flights, split **by flight** 70/15/15.
  - The controller only gets causal, noisy inputs: PM2.5, RH, GPS distance, and the previous sample's optical-gain estimate.
  - Inputs are normalised with fixed ranges, so the same encoding runs in hardware.
- **SNN, now actually spiking:**
  - Every input sends exactly one spike, at its TTFS latency. Membranes reset every sample, and the network runs 20 ticks.
  - β = 1 − 2⁻³, so the leak is a shift. No hidden biases.
  - The output accumulator represents z = −log₁₀(1 − ρ), which is linear in the gain in dB. An 8-bit LUT converts it back to ρ, rounding *down* so quantisation never starves the photodiode.
  - Trained with an asymmetric loss that punishes overshooting ρ; the weighting (300) was chosen on validation flights.
- **Week 8:**
  - Per-layer quantisation, quantisation-aware fine-tuning, and a bit-width sweep.
  - A bit-accurate integer model, using only add, shift, compare and saturate.
  - Golden vectors, verified by an independent re-implementation.
- **Benchmark:** every policy is run on the test flights, with mean ± 95% CI over flights. Baselines are tuned on train flights only. The Q-network is genuinely trained.

## Staleness experiment (does the SNN earn its place?)

Every controller now gets a 5th input, PM2.5 from 200 ms ago (`P.hist_lag`), so it can see whether smoke is thickening. The gain estimate's age is `P.gain_delay` (1 sample = 20 ms).

1. MATLAB: `generate_staleness_datasets` writes `data/dataset_d1.csv`, `dataset_d10.csv` and `dataset_d25.csv`. The flights are identical; only the age of the gain estimate differs (20, 200, 500 ms). It also trains ANFIS on each dataset if the Fuzzy Logic Toolbox is installed. Takes about 3 minutes, plus ANFIS time.
2. Python: `python run_staleness.py` (about 5 minutes per level, or `--quick`). For each level it runs the loss-weight sweep plus final training, quantisation, the golden-file check and the benchmark, all in `results/d1`, `results/d10` and `results/d25`. It then writes `results/staleness_summary.md` and `results/fig_staleness.pdf`.

A new baseline, **"Lookup table, all 5 inputs"**, is a table indexed by the same five 4-bit latencies the SNN sees (16⁵ addresses). Each cell holds a low quantile of ρ* from the training flights, with coarser fallbacks for empty cells, and the quantile is chosen on validation. Together with the 16-entry gain-only table, it is the bar the SNN has to clear.

**The main pipeline changed too:** the dataset now has 5 inputs, so re-run `generate_dataset` before `train_snn.py`. Python stops with a clear message if the dataset is old.

## Run order

MATLAB (from `MATLAB/`):
1. `generate_dataset` — writes `data/params.json` and `data/dataset.csv` (~1 min)
2. `link_budget_report` — dB table for the paper
3. `fig_channel_surfaces`, `fig_example_flight` — new Figs. 1–2
4. `train_anfis` — needs the Fuzzy Logic Toolbox; writes `data/anfis_test_pred.csv`.
   It learns z = −log₁₀(1 − ρ*) and backs off by a safety margin chosen on validation.

Python (from `Python/`, needs `torch snntorch pandas matplotlib`):
1. `python sweep_asym.py` — picks the loss asymmetry on validation flights, then retrains the final model with it
   (or `python train_snn.py` alone to use the default of 300)
2. `python quantize.py` — bit-width sweep, golden files in `golden/`, op counts
3. `python verify_golden.py` — independent check of the golden files (must print 0 mismatches)
4. `python benchmark.py` — Table I replacement (`results/benchmark_table.{md,tex,csv}`) and Fig. 7

## Results (workspace run; your MATLAB run will differ by a percent or two)

Staleness experiment, 22 test flights. Each cell is energy (% of oracle) / avoidable outage (%), by age of the gain estimate.

| Policy | 20 ms | 200 ms | 500 ms |
|---|---|---|---|
| Model-based estimate (full-precision gain) | 99.1 / 1.19 | 99.1 / 1.22 | 99.0 / 1.28 |
| Model-based estimate, 4-bit gain (16-entry LUT) | 97.7 / 1.90 | 97.7 / 1.97 | 97.6 / 2.09 |
| Lookup table, all 5 inputs | 98.3 / 6.64 | 98.3 / 6.51 | 98.2 / 6.74 |
| Hand-designed FLC | 92.8 / 3.27 | 92.8 / 3.23 | 92.7 / 3.17 |
| MLP Q-network (FP32) | 84.5 / 3.88 | 84.6 / 4.03 | 84.7 / 3.81 |
| SNN integer (8-bit weights, 12-bit membranes) | 87.3 / 1.53 | 80.3 / 1.20 | 84.7 / 1.68 |

**Conclusion: the SNN does not beat the 16-entry lookup table at any staleness level.** A stale estimate barely matters because the optical channel changes slowly. The median gain change over 500 ms is 0.12 dB (95th percentile 0.31 dB), which is smaller than the 0.5 dB estimation noise. The gain only drifts by about 1.3 dB over 5 s. The UAV moves at 3–5 m/s through plumes 50–150 m wide, so its environment changes on a timescale of tens of seconds.

The SNN's cost is about 170–185 event-driven adds, 480 shift-subtracts and 480 compares per inference. The integer model matches the golden files on 3000 of 3000 vectors at every level.
