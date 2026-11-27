Test snapshots: 22 | decision horizon 10 ms | unavoidable outage 31.49 %

10 ms-ahead received-power prediction RMSE (dB): last reading 0.94, linear 0.86, quadratic 0.85

| Policy | Energy (% of oracle) | Avoidable outage (%) | Ops / inference |
|---|---|---|---|
| Oracle rho* (true power at n+H) | 100.00 +- 0.00 | 0.00 +- 0.00 |  |
| Last reading, full precision | 92.97 +- 5.04 | 9.33 +- 6.60 | dB-to-W LUT + 1 div + 1 compare |
| Last reading, 4-bit (16-entry LUT) | 90.31 +- 6.48 | 9.70 +- 7.59 | 1 table read |
| Linear predictor (8 terms) | 93.21 +- 4.86 | 8.61 +- 6.52 | 8 MACs + dB-to-W LUT + 1 div |
| Quadratic predictor (36 terms) | 93.01 +- 5.19 | 8.76 +- 6.60 | 64 MACs + dB-to-W LUT + 1 div |
| MLP 7-32-16-1 (FP32) | 83.56 +- 9.47 | 3.47 +- 3.56 | 752 FP32 MACs + 48 ReLU + 1 exp |
| SNN float32 | 53.15 +- 13.90 | 2.98 +- 2.73 |  |
| SNN integer (golden model) | 49.09 +- 15.06 | 1.49 +- 1.26 | 549 event adds (max 617), 960 shift-subs, 960 compares, 1 LUT; 8-bit weights, 12-bit membranes |
