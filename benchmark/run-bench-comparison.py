import subprocess
import csv
import random
import re
import sys
import os
import argparse
import time

try:
    import psutil
except ImportError:
    psutil = None

try:
    import matplotlib.pyplot as plt
    import pandas as pd
except ImportError:
    print("Optimization: Install 'matplotlib' and 'pandas' to see the graph automatically.")
    plt = None

TEST_SIZES = list(range(1, 71)) # 1 to 50
DENSITY = 0.25 

def set_high_priority():
    if psutil:
        p = psutil.Process(os.getpid())
        p.nice(psutil.HIGH_PRIORITY_CLASS)
    if sys.platform != "win32":
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (resource.RLIM_INFINITY, resource.RLIM_INFINITY))

def cleanup_zombies():
    if psutil:
        try:
            parent = psutil.Process(os.getpid())
            for child in parent.children(recursive=True):
                child.kill()
        except: pass

def generate_realistic_graph(n_args):
    with open("af.lp", "w") as f:
        f.write("arg(target). enf(target).\n")
        for i in range(1, n_args + 1): f.write(f"arg(a{i}).\n")
        num_threats = max(1, n_args // 10)
        for i in range(1, num_threats + 1):
            f.write(f"att(a{i}, a{i+num_threats}). att(a{i+num_threats}, a{i}). att(a{i}, target).\n")
        for i in range(1, n_args + 1):
            for j in range(1, n_args + 1):
                if i != j and random.random() < DENSITY: f.write(f"att(a{i}, a{j}).\n")

def generate_zero_opt_graph(n_args):
    with open("af.lp", "w") as f:
        f.write("arg(target). enf(target).\n")
        for i in range(1, n_args + 1): f.write(f"arg(a{i}).\n")
        if n_args >= 2: f.write("att(a1, target). att(a2, a1).\n")
        for i in range(3, n_args + 1):
            for j in range(3, n_args + 1):
                if i != j and random.random() < DENSITY: f.write(f"att(a{i}, a{j}).\n")

def plot_results(filename):
    if not plt: return
    try:
        df = pd.read_csv(filename)
        for col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')
        
        plt.figure(figsize=(10, 6))
        for col in df.columns:
            if "_Time_s" in col:
                plt.plot(df['Arguments'], df[col], marker='o', label=col.replace('_Time_s',''))
        
        plt.yscale('log') 
        plt.xlabel('Number of Arguments')
        plt.ylabel('Time (seconds) - Log Scale')
        plt.title('AF Enforcement Performance Comparison')
        plt.grid(True, which="both", ls="-", alpha=0.5)
        plt.legend()
        
        plot_file = "benchmark_plot.png"
        plt.savefig(plot_file)
        print(f"\n[VISUALIZATION] Diagram saved to '{plot_file}'")
    except Exception as e:
        print(f"\n[PLOT ERROR] Could not generate diagram: {e}")

def get_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--modern", action="store_true")
    parser.add_argument("--jakob", action="store_true")
    parser.add_argument("--sa", action="store_true")
    parser.add_argument("--apx-sa", action="store_true", dest="apx_sa")
    parser.add_argument("--zero-opt", action="store_true")
    parser.add_argument("-r", "--repetitions", type=int, default=1)
    parser.add_argument("-p", "--prune", action="store_true")
    parser.add_argument("--modattdel", action="store_true")
    parser.add_argument("--show-models", action="store_true")
    parser.add_argument("--beast-mode", action="store_true")
    parser.add_argument("--max-resources", action="store_true")
    return parser.parse_args()

def run_benchmark():
    args = get_args()
    active_solvers = [s for s in ["modern", "jakob", "sa", "apx-sa"] if getattr(args, s.replace("-","_"))]
    if not active_solvers: active_solvers = ["modern", "apx-sa"]

    set_high_priority()
    csv_name = 'benchmark_results.csv'
    
    with open(csv_name, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        headers = ['Arguments', 'Opt'] + [f"{s.replace('-','_').title()}_Time_s" for s in active_solvers]
        writer.writerow(headers)
        
        try:
            for size in TEST_SIZES:
                print(f"Size: {size:2} | ", end="", flush=True)
                if args.zero_opt: generate_zero_opt_graph(size)
                else: generate_realistic_graph(size)
                
                cmd = ["python", "bench-non-grounded.py"]
                for s in active_solvers: cmd.append(f"--{s}")
                if args.repetitions != 1: cmd.extend(["-r", str(args.repetitions)])
                if args.prune: cmd.append("-p")
                if args.modattdel: cmd.append("--modattdel")
                if args.beast_mode: cmd.append("--beast-mode")
                
                try:
                    res = subprocess.run(cmd, capture_output=True, text=True, timeout=1000)
                    output = res.stdout
                    
                    row = [size]
                    current_opts = []
                    solver_times = []
                    
                    for s in active_solvers:
                        # Modified regex to capture negative values and "-inf"
                        m = re.search(rf'{s}\s+\|\s*([^\s]+)\s*\|.*\|\s+([0-9.]+)\s*[a-z]*\s*$', output, re.M)
                        if m:
                            current_opts.append(m.group(1))
                            solver_times.append(m.group(2))
                    
                    if not current_opts: raise RuntimeError("Regex failed to parse output.")
                    
                    row.append(current_opts[0])
                    row.extend(solver_times)
                    writer.writerow(row)
                    csvfile.flush()
                    
                    print(f"Opt: {current_opts[0]} | Times: {' / '.join(solver_times)}s")
                    
                except subprocess.TimeoutExpired:
                    print("TIMEOUT")
                    writer.writerow([size, "TIMEOUT"] + ["TIMEOUT"]*len(active_solvers))
                    csvfile.flush()

        except KeyboardInterrupt:
            print("\n\nStopped by user. Saving partial results...")
            cleanup_zombies()
            
    plot_results(csv_name)
    print("Suite Complete.")

if __name__ == "__main__":
    run_benchmark()