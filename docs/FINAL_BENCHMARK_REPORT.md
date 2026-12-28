# Benchmark report

## Public scenarios

Each scenario lasts 240 ticks. Aggregate = 0.70 × mean + 0.30 × minimum. The original runner prints 668.85 for the uploaded version. The uploaded notes report 668.80.

| Controller | Valley Ops | Gale Corridor | Cold Chain Surge | Frontier Relay | Mean | Min | Aggregate | Drops | On time |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| starter | 200.95 | 176.90 | 215.88 | 100.22 | 173.49 | 100.22 | 151.51 | 107 | 78 |
| Stage 2 | 688.01 | 650.96 | 663.96 | 595.87 | 649.70 | 595.87 | 633.55 | 384 | 356 |
| Uploaded | 711.84 | 697.04 | 707.13 | 628.52 | 686.13 | 628.52 | 668.85 | 389 | 373 |
| Final | 711.84 | 701.20 | 714.58 | 628.91 | 689.13 | 628.91 | 671.07 | 393 | 377 |

## Component scores and operating totals

Value, SLA, efficiency, safety and early bonus are points. CPU covers decide calls in one replay-enabled sandbox run per map using the official runner functions. Timing varies with concurrent load. The checker timings are recorded separately.

| Controller | Map | Value | SLA | Efficiency | Safety | Early | Drops | On time | Crashes | NFZ | Invalid | CPU ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| starter | Valley Ops | 99.05 | 49.75 | 48.49 | 0.00 | 3.66 | 28 | 22 | 9 | 0 | 0 | 6.81 |
| starter | Gale Corridor | 89.19 | 43.44 | 40.46 | 0.00 | 3.81 | 26 | 20 | 8 | 0 | 0 | 7.16 |
| starter | Cold Chain Surge | 102.47 | 42.65 | 65.81 | 0.00 | 4.95 | 38 | 26 | 9 | 0 | 0 | 5.51 |
| starter | Frontier Relay | 52.09 | 22.33 | 25.17 | 0.00 | 0.63 | 15 | 10 | 10 | 0 | 0 | 6.62 |
| Stage 2 | Valley Ops | 293.70 | 159.15 | 94.86 | 125.00 | 15.30 | 99 | 94 | 0 | 0 | 0 | 1952.65 |
| Stage 2 | Gale Corridor | 268.25 | 145.42 | 94.75 | 125.00 | 17.54 | 103 | 96 | 0 | 0 | 0 | 2077.9 |
| Stage 2 | Cold Chain Surge | 278.78 | 149.53 | 95.17 | 125.00 | 15.48 | 109 | 99 | 0 | 0 | 0 | 1695.67 |
| Stage 2 | Frontier Relay | 235.93 | 127.14 | 96.31 | 125.00 | 11.49 | 73 | 67 | 0 | 0 | 0 | 3212.29 |
| Uploaded | Valley Ops | 302.79 | 165.97 | 100.85 | 125.00 | 17.23 | 95 | 93 | 0 | 0 | 0 | 2844.99 |
| Uploaded | Gale Corridor | 292.01 | 160.43 | 100.09 | 125.00 | 19.51 | 104 | 101 | 0 | 0 | 0 | 3095.94 |
| Uploaded | Cold Chain Surge | 304.01 | 162.41 | 101.26 | 125.00 | 14.45 | 114 | 106 | 0 | 0 | 0 | 3606.87 |
| Uploaded | Frontier Relay | 250.30 | 137.54 | 103.83 | 125.00 | 11.85 | 76 | 73 | 0 | 0 | 0 | 4818.43 |
| Final | Valley Ops | 302.79 | 165.97 | 100.85 | 125.00 | 17.23 | 95 | 93 | 0 | 0 | 0 | 1912.29 |
| Final | Gale Corridor | 294.10 | 161.36 | 101.13 | 125.00 | 19.61 | 105 | 101 | 0 | 0 | 0 | 2403.76 |
| Final | Cold Chain Surge | 307.88 | 164.88 | 101.03 | 125.00 | 15.79 | 117 | 110 | 0 | 0 | 0 | 2166.15 |
| Final | Frontier Relay | 250.30 | 137.54 | 104.22 | 125.00 | 11.85 | 76 | 73 | 0 | 0 | 0 | 2407.38 |

## Generalization tests

The uploaded generator produced seven scenario families with 145–205 orders, variable budgets, pad counts, outages, winds, storms, recon and cargo. Both controllers used identical inputs and the original simulation engine. Counts are totals. Missed counts distinct orders loaded at least once and never delivered. CPU is mean decision CPU seconds per scenario.

| Seeds | Controller | Mean | Min | Drops | On time | Crashes | NFZ | Invalid | Missed | CPU s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 154–237 | Uploaded | 649.38 | 495.51 | 9089 | 8531 | 4 | 2 | 0 | 134 | 4.66 |
| 154–237 | Final | 653.93 | 517.98 | 9162 | 8586 | 0 | 0 | 0 | 127 | 2.91 |
| 2401–2421 | Uploaded | 661.98 | 526.79 | 2361 | 2243 | 2 | 6 | 0 | 30 | 3.7 |
| 2401–2421 | Final | 666.51 | 519.47 | 2360 | 2244 | 0 | 0 | 0 | 31 | 3.04 |
| 4102–4122 | Uploaded | 652.3 | 504.78 | 2217 | 2078 | 0 | 1 | 0 | 36 | 4.42 |
| 4102–4122 | Final | 652.91 | 512.68 | 2229 | 2094 | 0 | 0 | 0 | 42 | 3.0 |
| 8211–8224 | Uploaded | 658.29 | 548.14 | 1492 | 1401 | 0 | 3 | 0 | 22 | 4.15 |
| 8211–8224 | Final | 667.23 | 548.71 | 1510 | 1413 | 0 | 0 | 0 | 22 | 2.77 |
| All 140 | Uploaded | 652.6 | 495.51 | 15159 | 14253 | 6 | 12 | 0 | 222 | 4.43 |
| All 140 | Final | 656.99 | 512.68 | 15261 | 14337 | 0 | 0 | 0 | 222 | 2.93 |

Seeds 154–237 reproduce the supplied stress suite. Sets 2401–2421 and 4102–4122 were also inspected during development. Only 8211–8224 were reserved for a final comparison after code selection. These are synthetic tests from one generator. They cannot predict the seven private results. The final bot won 87 of 140 comparisons and lost 53. The weakest result in set 2401–2421 declined even as its mean improved.

## Selection evidence

Across all four public maps, raising the fixed reserve produced 663.02, reducing the fixed search budget to 4,200 produced 666.68, and a moving reward denominator caused a crash. The retained policy uses selective storm protection and scales search with outstanding jobs. Public gains are modest. Recovery under changing conditions was the main selection criterion.
