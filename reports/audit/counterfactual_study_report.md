# Counterfactual Entry Study Report

Generated on: 2026-11-29
Dataset size: $n = 559$ mature episodes.

## Summary Table

| Strategy   |   n |   Win Rate (%) |   Mean Ret (%) |   Median Ret (%) |   Mean Excess (%) |   t-stat (Excess) |   Stop Hit (%) |
|:-----------|----:|---------------:|---------------:|-----------------:|------------------:|------------------:|---------------:|
| T0         | 559 |          41.14 |          -0.78 |            -2.25 |              1.31 |              2.45 |          16.1  |
| T1         | 559 |          38.28 |          -1.37 |            -2.78 |              1.21 |              2.29 |          16.46 |
| T2         | 555 |          39.28 |          -1.25 |            -2.42 |              1.36 |              2.61 |          16.22 |
| T3         | 555 |          39.28 |          -1.16 |            -2.44 |              1.4  |              2.75 |          16.22 |
| T5         | 551 |          35.21 |          -1.68 |            -3.06 |              1.3  |              2.47 |          16.33 |
| PB         | 283 |          34.28 |          -1.94 |            -3.88 |              0.65 |              1.01 |          22.97 |

## Methodology Notes
- **T+0:** Immediate entry at the open of the first session following recommendation close.
- **T+1 to T+5:** Delayed entry at the open of session $N$ after recommendation.
- **Pullback (PB):** Entry on the open of the first session within 5 days where the session low breached or touched the 20-session EMA.
- **Excess Return:** Measured against NIFTY 500 (^CRSLDX) over the exact same holding window.
