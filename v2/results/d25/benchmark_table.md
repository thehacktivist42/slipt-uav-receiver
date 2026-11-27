Test flights: 22 | unavoidable optical outage (even rho* fails): 5.37 %

| Policy | Energy (% of oracle) | Avoidable outage (%) | RMSE vs rho* | Ops / inference |
|---|---|---|---|---|
| Oracle rho* (perfect, current info) | 100.00 +- 0.00 | 0.00 +- 0.00 | 0.0000 | n/a (needs true current channel) |
| Constant rho (tuned) | 72.60 +- 4.95 | 5.72 +- 5.83 | 0.2279 | 0 |
| Static PM2.5 cutoff (tuned) | 76.94 +- 7.90 | 10.18 +- 8.81 | 0.1753 | 1 compare |
| Hand-designed FLC (6 rules) | 92.98 +- 3.91 | 3.49 +- 3.87 | 0.1227 | ~40 FP32 ops + 1 div |
| Model-based estimate (tuned margin) | 97.19 +- 2.43 | 1.47 +- 1.55 | 0.1090 | 1 dB-to-linear LUT + 1 div + 1 compare |
| Model-based estimate, 4-bit input | 94.07 +- 4.91 | 2.02 +- 2.20 | 0.1436 | 16-entry LUT (no arithmetic) |
| Lookup table, all 5 inputs (4-bit each) | 92.04 +- 4.14 | 4.89 +- 2.23 | 0.1202 | 1 table read (1630 filled cells + fallbacks; 1 MiB if stored flat) |
| MLP Q-network (5-64-64-11, FP32) | 80.69 +- 8.00 | 8.91 +- 7.35 | 0.1520 | 5,120 FP32 MACs + 139 ReLU/argmax |
| SNN float32 | 86.81 +- 7.96 | 7.38 +- 4.86 | 0.1920 | same event structure, FP32 |
| SNN integer (golden model) | 83.95 +- 8.99 | 8.16 +- 5.53 | 0.2167 | 135 event-driven adds (max 164), 480 shift-subs, 480 compares, 1 LUT; 8-bit weights, 12-bit membranes |
