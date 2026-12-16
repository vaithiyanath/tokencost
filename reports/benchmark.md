# Offline context benchmark

o200k_base, 3 repeats. No model, provider cache or bill. Blank fields are unknown.
Evidence checks only. Not a task accuracy or billed savings measurement.

|Configuration|Runs|Skipped|Before|After|Reduction|Checks passed|Median ms|
|---|---:|---:|---:|---:|---:|---:|---:|
|Baseline|30|0|60600|60600|0.00%|30|0.00|
|RTK|30|0|60600|34884|42.44%|18|0.01|
|Serena|30|0|60600|42216|30.34%|27|992.66|
|Headroom|30|0|60600|24708|59.23%|27|538.14|
|RTK + Serena + Headroom|30|0|60600|6192|89.78%|12|1982.21|
|TokenCost adaptive|30|0|60600|9969|83.55%|30|10.29|
