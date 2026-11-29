# Counterfactual Entry Study Report

Generated on: 2026-11-27
Dataset size: $n = 559$ mature episodes.

## Summary Table

| Strategy   |   n |   Win Rate (%) |   Mean Ret (%) |   Median Ret (%) |   Mean Excess (%) |   t-stat (Excess) |   Stop Hit (%) |
|:-----------|----:|---------------:|---------------:|-----------------:|------------------:|------------------:|---------------:|
| T0         | 559 |          41.14 |          -0.69 |            -2.25 |              1.4  |              2.67 |          15.92 |
| T1         | 558 |          38.53 |          -1.27 |            -2.71 |              1.33 |              2.58 |          16.31 |
| T2         | 555 |          39.46 |          -1.15 |            -2.41 |              1.46 |              2.85 |          16.04 |
| T3         | 554 |          39.35 |          -1.07 |            -2.44 |              1.52 |              3.04 |          16.06 |
| T5         | 551 |          35.21 |          -1.68 |            -3.06 |              1.3  |              2.47 |          16.33 |
| PB         | 283 |          34.28 |          -1.94 |            -3.88 |              0.65 |              1.01 |          22.97 |

## Methodology Notes
- **T+0:** Immediate entry at the open of the first session following recommendation close.
- **T+1 to T+5:** Delayed entry at the open of session $N$ after recommendation.
- **Pullback (PB):** Entry on the open of the first session within 5 days where the session low breached or touched the 20-session EMA.
- **Excess Return:** Measured against NIFTY 500 (^CRSLDX) over the exact same holding window.
