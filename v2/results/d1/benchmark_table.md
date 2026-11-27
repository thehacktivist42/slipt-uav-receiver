Test flights: 22 | unavoidable optical outage (even rho* fails): 5.37 %

| Policy | Energy (% of oracle) | Avoidable outage (%) | RMSE vs rho* | Ops / inference |
|---|---|---|---|---|
| Oracle rho* (perfect, current info) | 100.00 +- 0.00 | 0.00 +- 0.00 | 0.0000 | n/a (needs true current channel) |
| Constant rho (tuned) | 72.60 +- 4.95 | 5.72 +- 5.83 | 0.2279 | 0 |
| Static PM2.5 cutoff (tuned) | 76.94 +- 7.90 | 10.18 +- 8.81 | 0.1753 | 1 compare |
| Hand-designed FLC (6 rules) | 93.02 +- 3.97 | 3.57 +- 3.95 | 0.1221 | ~40 FP32 ops + 1 div |
| Model-based estimate (tuned margin) | 97.41 +- 2.19 | 1.36 +- 1.37 | 0.1033 | 1 dB-to-linear LUT + 1 div + 1 compare |
| Model-based estimate, 4-bit input | 94.34 +- 4.69 | 1.89 +- 2.05 | 0.1397 | 16-entry LUT (no arithmetic) |
| Lookup table, all 5 inputs (4-bit each) | 91.88 +- 4.35 | 4.95 +- 2.33 | 0.1269 | 1 table read (1643 filled cells + fallbacks; 1 MiB if stored flat) |
| MLP Q-network (5-64-64-11, FP32) | 80.64 +- 7.99 | 8.88 +- 7.33 | 0.1526 | 5,120 FP32 MACs + 139 ReLU/argmax |
| SNN float32 | 84.31 +- 8.41 | 2.23 +- 1.69 | 0.2970 | same event structure, FP32 |
| SNN integer (golden model) | 81.85 +- 9.75 | 1.73 +- 1.44 | 0.3267 | 130 event-driven adds (max 139), 480 shift-subs, 480 compares, 1 LUT; 8-bit weights, 12-bit membranes |
