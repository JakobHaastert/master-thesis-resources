# What is this?
This is the code for my masters thesis. Without context, it is just gibberish. I will link the corresponding thesis once it is uploaded.
# How to use?
- Get a python environment and install the required packages including clingo, matplotlib etc.
- To calculate AttDel or ModAttDel, run calc_attdel.py. The script accepts the following flags:
  - `--modern`, `--jakob`, `--sa`, `--apx-sa`: select which logic variant(s) to run. If none are provided, all variants are executed.
  - `-r`, `--repetitions N`: repeat each selected approach N times.
  - `-p`, `--prune`: enable pruning logic from prune.lp when available.
  - `--show-models`: print the optimal deletion set from the final run.
  - `--modattdel`: compute the ModAttDel score.
  - `--beast-mode`: use all available CPU cores and more aggressive solver settings.
  - `--max-resources`: raise process priority and resource limits.
  - `--debug`: enable debug-oriented behavior.
  - `-h`, `--help`: show the full command-line help.
- Example: `python calc_attdel.py --modern --sa --repetitions 3 --prune --show-models`
- For benchmarking, place the AFs from [here](https://zenodo.org/records/17949380) into the benchmark/detailed-bench/AFs folder and run bench-realworld.py. You can modify the run using the config.json

# Benchmark result
the bench result in the thesis was the result /benchmark/detailed-bench/results/benchmark_realworld_20260514_170530_first200.csv

# Sources and AI usage
Most script code is AI generated, verified and tested rigorously by me. 
Many abstract argumentation clingo solutions are based on the ASPARTIX system, e.g the calculation of strongly admissible sets, grounded-modern.lp, grounded.lp and complete.lp. See thesis sources for more info.