# Pick-Day Warning Signals Study Report

Generated on: 2026-11-27
Dataset size: $n = 806$ evaluated episodes.

## Summary Table by Warning Signal

| Warning Factor                     |   n |   Failure Rate (%) |   Mean Excess (%) |
|:-----------------------------------|----:|-------------------:|------------------:|
| High ATR (>1.3x median)            | 172 |              27.91 |              0.53 |
| Normal ATR                         | 634 |              32.97 |              1.73 |
| Volume Divergence (Vol < 0.7x med) | 112 |              39.29 |              2.75 |
| Normal Volume                      | 694 |              30.69 |              1.26 |
| Chased (>10% above EMA20)          | 149 |              37.58 |             -1.43 |
| Not Chased                         | 657 |              30.59 |              2.19 |

## Methodology Notes
- **High ATR:** 14-period Average True Range (ATR) relative to price exceeds 1.3$	imes$ its 60-session median baseline.
- **Volume Divergence:** Recommendation day volume is $< 0.7	imes$ the 20-session median volume (lack of institutional accumulation).
- **Chased:** Recommendation close is $> 10\%$ above the 20-session EMA (`ext_vs_ema20 > 10.0`).
- **Failure Rate:** Share of episodes meeting the audit failure criteria (21-session return $\le -5\%$ or excess return $\le -5\%$ or stop hit first).
