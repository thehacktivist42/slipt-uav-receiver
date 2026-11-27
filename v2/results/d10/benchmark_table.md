Test flights: 22 | unavoidable optical outage (even rho* fails): 5.37 %

| Policy | Energy (% of oracle) | Avoidable outage (%) | RMSE vs rho* | Ops / inference |
|---|---|---|---|---|
| Oracle rho* (perfect, current info) | 100.00 +- 0.00 | 0.00 +- 0.00 | 0.0000 | n/a (needs true current channel) |
| Constant rho (tuned) | 72.60 +- 4.95 | 5.72 +- 5.83 | 0.2279 | 0 |
| Static PM2.5 cutoff (tuned) | 76.94 +- 7.90 | 10.18 +- 8.81 | 0.1753 | 1 compare |
| Hand-designed FLC (6 rules) | 93.00 +- 3.94 | 3.54 +- 3.92 | 0.1223 | ~40 FP32 ops + 1 div |
| Model-based estimate (tuned margin) | 97.33 +- 2.28 | 1.38 +- 1.43 | 0.1054 | 1 dB-to-linear LUT + 1 div + 1 compare |
| Model-based estimate, 4-bit input | 94.23 +- 4.78 | 1.94 +- 2.10 | 0.1412 | 16-entry LUT (no arithmetic) |
| Lookup table, all 5 inputs (4-bit each) | 91.98 +- 4.25 | 4.93 +- 2.28 | 0.1244 | 1 table read (1640 filled cells + fallbacks; 1 MiB if stored flat) |
| MLP Q-network (5-64-64-11, FP32) | 80.63 +- 7.98 | 8.86 +- 7.30 | 0.1528 | 5,120 FP32 MACs + 139 ReLU/argmax |
| SNN float32 | 86.89 +- 8.02 | 3.93 +- 3.41 | 0.2251 | same event structure, FP32 |
| SNN integer (golden model) | 85.16 +- 8.78 | 2.71 +- 3.10 | 0.2701 | 139 event-driven adds (max 148), 480 shift-subs, 480 compares, 1 LUT; 8-bit weights, 12-bit membranes |
