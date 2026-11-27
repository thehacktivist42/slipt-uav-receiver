Energy (% of oracle) / avoidable outage (%) on test flights, by age of the gain estimate

| Policy | 20 ms | 200 ms | 500 ms |
|---|---|---|---|
| Model-based estimate (tuned margin) | 97.4 / 1.36 | 97.3 / 1.38 | 97.2 / 1.47 |
| Model-based estimate, 4-bit input | 94.3 / 1.89 | 94.2 / 1.94 | 94.1 / 2.02 |
| Lookup table, all 5 inputs (4-bit each) | 91.9 / 4.95 | 92.0 / 4.93 | 92.0 / 4.89 |
| Hand-designed FLC (6 rules) | 93.0 / 3.57 | 93.0 / 3.54 | 93.0 / 3.49 |
| MLP Q-network (5-64-64-11, FP32) | 80.6 / 8.88 | 80.6 / 8.86 | 80.7 / 8.91 |
| SNN integer (golden model) | 81.8 / 1.73 | 85.2 / 2.71 | 84.0 / 8.16 |
