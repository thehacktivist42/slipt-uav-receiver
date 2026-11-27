# Smog-model validation (paper Section VI-A)

Fits the dry mass extinction efficiency `Q_ext` and the hygroscopic exponent `g` of
paper eq. (1) to Delhi data, and tests the fitted model on a held-out winter.

## Run

```
python fit_visibility.py --metar "../Weather Files" --pm <CPCB files ...> --out results
python fit_visibility.py --metar "../Weather Files" --selftest --out results_selftest
```

Needs Python 3 with numpy, pandas, scipy, matplotlib, statsmodels, openpyxl
(`pip install statsmodels openpyxl`). Run time is about 1 minute (bootstrap).

**Input files**
- METAR: the four IEM exports in `Weather Files` (VIDP, Nov–Feb 2022–23 to 2025–26).
- PM2.5: CPCB CCR exports (Excel or CSV) for the station "IGI Airport (T3), Delhi - IMD",
  parameter PM2.5, **1-hour** averages, same four winters. The reader looks for the header row
  that starts with "From Date" and a single PM2.5 column. It assumes the CCR times are in IST and
  that each value covers [From Date, To Date). It refuses any file whose interval is not 1 hour.

## Method and the source of each choice

| Step | Choice | Source |
|---|---|---|
| Visibility | 4-digit group after the wind group of the raw METAR; reports are rounded **down** to 50 m (<800 m), 100 m (<5 km) or 1 km steps, so mid-step V + step/2 is used | ICAO Annex 3, 20th ed., App. 3, 4.2.4.1 |
| Extinction | b_obs = ln(20)/V: daytime aeronautical visibility = MOR, defined by 5 % transmittance | WMO-No. 8 (CIMO Guide), Vol. I, ch. 9, 9.1 |
| Day only | sun elevation ≥ 5° (NOAA solar-position equations, checked: sunrise 07:10 and sunset 17:30 IST on 21 Dec) | Aeronautical visibility at night can be set by 1000 cd lights, not MOR (ICAO definition) |
| RH | from METAR integer T and Td, Magnus form e_s = 6.1094 exp(17.625 T/(T+243.04)) | Alduchov & Eskridge 1996 |
| Excluded weather | any FG (incl. MIFG, BCFG, VCFG), precipitation, TS, dust/sand; HZ, BR, FU kept | fog/rain/dust are not the PM2.5 smog regime |
| Excluded humidity | RH > 0.95 (droplet regime) | |
| Hourly join | every METAR inside the CPCB hour [start, end) in UTC; b averaged; hour dropped if any report in it fails QC | |
| PM2.5 QC | drop ≤ 0 and runs of ≥ 4 identical hourly values (stuck sensor) | |
| Rayleigh | b_R = 0.0115 km⁻¹ (air at 550 nm, standard conditions), same value as `params_v2.m` | Bodhaine et al. 1999 |
| Fit | y = ln[(b_obs − b_R)/(1e-3 PM)] = ln Q + g·[−ln(1−RH)], robust Huber regression (statsmodels RLM) | |
| Validation | train 2022–23 to 2024–25, test 2025–26; also leave-one-winter-out | |
| Uncertainty | 95 % percentile intervals, 2000 bootstrap resamples of whole days (500 of whole weeks as a check) | |
| Checks | OLS vs robust; no mid-step correction; RH ≤ 0.90 only; g = 0 model; the draft's Q = 3.8, g = 0.5; residual medians by RH bin | |
| Measurement error in RH | reliability ratio of x from ±0.5 °C rounding of METAR T and Td (Monte Carlo); an OLS slope is attenuated by this factor | |

## Outputs (`--out` folder)

- `metar_qc_summary.json`: reports per winter and why each was excluded
- `pm_qc_summary.json`: PM2.5 hours kept or removed per file
- `hourly_merged.csv`: every hour used, with b_obs, RH, PM2.5, T, Td
- `fit_summary.json`: fitted Q and g, confidence intervals, test scores, sensitivity checks
- `fig_visibility_validation.pdf`: predicted vs reported visibility on the held-out winter, and residuals vs RH

## Result (19 Nov 2026, run on the CPCB files for IGI Airport (T3), Delhi - IITM)

Data: 3006 usable daytime hours (418 / 818 / 876 / 894 for 2022–23 … 2025–26).
The station has almost no PM2.5 for Nov–Dec 2022, so 2022–23 covers only Jan–Feb.
Time alignment checked: corr(ln PM2.5, ln b_obs) peaks at zero hour shift (0.807; 0.79 at ±1 h),
which confirms the CCR times are IST hour-starting intervals.

| Fit | Q_ext (m²/g) | g | n |
|---|---|---|---|
| Train 2022–25 (robust) | 12.4 [11.6, 13.2] | 0.20 [0.14, 0.27] | 2112 |
| Train, OLS | 12.6 | 0.21 | 2112 |
| **All four winters (used in params_v2.m)** | **12.2 [11.7, 12.8]** | **0.25 [0.20, 0.30]** | 3006 |
| Week-block bootstrap (train) | [11.4, 13.4] | [0.11, 0.29] | |

Held-out winter 2025–26 (894 h):

| Model | R² of ln V | median abs. error | within ×1.5 | median predicted/reported V |
|---|---|---|---|---|
| Fitted | 0.70 | 18.5 % | 87 % | 1.08 |
| g = 0 (no humidity) | 0.62 | 19.9 % | 82 % | 1.06 |
| Draft values Q = 3.8, g = 0.5 | −2.97 | 178 % | 1 % | 2.78 |

Leave-one-winter-out: Q 11.9–12.8, g 0.20–0.32; median abs. error 18.5–32 %, R² −0.13 (2022–23,
Jan–Feb only), 0.16 (2023–24), 0.61 (2024–25), 0.70 (2025–26).

Sensitivity (train): no mid-step correction Q 12.7 / g 0.21; RH ≤ 0.90 Q 12.7 / g 0.17;
PM2.5 ≥ 10 Q 12.4 / g 0.21; dropping the first hour after a PM gap Q 12.4 / g 0.20.
Including night hours gives g ≈ 0.00 (Q 12.1), consistent with night visibility not being MOR.
Reliability of x from T/Td rounding: 0.97 (g attenuated by about 3 %).
Residuals: the model overestimates visibility by a median of 13–23 % per bin above 85 % RH
(training) and above 70 % RH (test), so humidity growth at high RH is under-represented.

Interpretation: Q_ext = 12.2 m²/g is an effective, visibility-based value. It is about 3× the
ambient ratio of means reported by Tiwari et al. 2014 (3.75 m²/g, 2011–12) and also absorbs
coarse particles, gases, any bias in observer-reported visibility and the monitor–observer
separation. The raw daytime median of (b_obs − b_R)/PM2.5 is 14.7 m²/g (IQR 11.7–19.0).

Self-test (synthetic PM2.5 from Q = 2.4, g = 0.6 on the real METAR hours): recovered
Q = 2.415 [2.375, 2.454], g = 0.591 [0.573, 0.609]. Outputs in `results_selftest/`.

## Known limitations to state in the paper

- METAR visibility is reported in coarse steps (100 m between 0.8 and 5 km; 1 km above 5 km).
- RH comes from whole-degree T and Td; near saturation this is a large relative error in (1 − RH).
- Ground-level, horizontal measurements: valid for the low-altitude path, not for the PM2.5 profile aloft.
- PM2.5 and visibility are measured at different points on the airport.
- In the simulator, the Kim exponent p(V) also scales the small Rayleigh term (it should scale as λ⁻⁴).
  The effect is below 0.03 dB over 1.2 km.
