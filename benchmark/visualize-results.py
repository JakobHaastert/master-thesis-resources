import os
import glob
import csv
import matplotlib.pyplot as plt

def main():
    print("==================================================")
    print("   AF BENCHMARK VISUALIZER                        ")
    print("==================================================\n")

    folders = sorted(glob.glob("Benchmark_Run_*"), reverse=True)
    if not folders:
        print("[ERROR] No 'Benchmark_Run_' folders found. Run the master suite first.")
        return
        
    target_folder = folders[0]
    print(f"[IO] Loading data from the latest run: {target_folder}")

    csv_files = sorted(glob.glob(os.path.join(target_folder, "*.csv")))
    if not csv_files:
        print("[ERROR] No CSV files found inside the folder.")
        return

    print(f"[IO] Found {len(csv_files)} experiments to visualize.\n")

    figures_created = 0
    for csv_file in csv_files:
        title = os.path.basename(csv_file).replace(".csv", "").replace("_", " ")
        
        sizes = []
        solver_data = {}
        
        with open(csv_file, 'r') as f:
            reader = csv.reader(f)
            headers = next(reader)
            
            solvers = [h.replace("_Avg_Time_s", "") for h in headers if h.endswith("_Avg_Time_s")]
            
            for s in solvers:
                solver_data[s] = {"time": [], "conflicts": []}
                
            for row in reader:
                if not row: continue
                sizes.append(int(row[0])) 
                
                for s in solvers:
                    time_idx = headers.index(f"{s}_Avg_Time_s")
                    conf_idx = headers.index(f"{s}_Avg_Conflicts")
                    solver_data[s]["time"].append(float(row[time_idx]))
                    solver_data[s]["conflicts"].append(int(row[conf_idx]))
                    
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))
        fig.suptitle(title, fontsize=16, fontweight='bold')
        
        for s in solvers:
            ax1.plot(sizes, solver_data[s]["time"], marker='o', label=s, linewidth=2.5, markersize=8)
        
        ax1.set_title("Wall-Clock Time", fontsize=14)
        ax1.set_xlabel("Graph Size (|A|)", fontsize=12)
        ax1.set_ylabel("Seconds (Log Scale)", fontsize=12)
        ax1.set_yscale("log", base=2)  # CRITICAL: Log scale for exponential time
        ax1.grid(True, which="both", ls="--", alpha=0.6)
        ax1.legend(fontsize=12)
        
        for s in solvers:
            ax2.plot(sizes, solver_data[s]["conflicts"], marker='s', label=s, linewidth=2.5, markersize=8)
            
        ax2.set_title("Solver Conflicts", fontsize=14)
        ax2.set_xlabel("Graph Size (|A|)", fontsize=12)
        ax2.set_ylabel("Conflicts (Log Scale)", fontsize=12)
        ax2.set_yscale("symlog", base=2) # symlog handles 0 values safely while still showing exponential growth
        ax2.grid(True, which="both", ls="--", alpha=0.6)
        ax2.legend(fontsize=12)
        
        plt.tight_layout()
        figures_created += 1

    print(f"[SUCCESS] Generated {figures_created} charts. Opening windows now...")
    print("Close the chart windows to end the script.")
    plt.show()

if __name__ == "__main__":
    main()