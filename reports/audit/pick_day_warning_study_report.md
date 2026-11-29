# Pick-Day Warning Signals Study Report

Generated on: 2026-11-29
Dataset size: $n = 804$ evaluated episodes.

## Summary Table by Warning Signal

| Warning Factor                     |   n |   Failure Rate (%) |   Mean Excess (%) |
|:-----------------------------------|----:|-------------------:|------------------:|
| High ATR (>1.3x median)            | 171 |              27.49 |              0.67 |
| Normal ATR                         | 633 |              33.02 |              1.73 |
| Volume Divergence (Vol < 0.7x med) | 111 |              39.64 |              2.75 |
| Normal Volume                      | 693 |              30.59 |              1.29 |
| Chased (>10% above EMA20)          | 148 |              37.16 |             -1.31 |
| Not Chased                         | 656 |              30.64 |              2.19 |

## Methodology Notes
- **High ATR:** 14-period Average True Range (ATR) relative to price exceeds 1.3$	imes$ its 60-session median baseline.
- **Volume Divergence:** Recommendation day volume is $< 0.7	imes$ the 20-session median volume (lack of institutional accumulation).
- **Chased:** Recommendation close is $> 10\%$ above the 20-session EMA (`ext_vs_ema20 > 10.0`).
- **Failure Rate:** Share of episodes meeting the audit failure criteria (21-session return $\le -5\%$ or excess return $\le -5\%$ or stop hit first).
