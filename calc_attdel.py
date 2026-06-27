import clingo
import os
import time
import argparse
import multiprocessing
import sys

try:
    import psutil
except ImportError:
    psutil = None

LOGIC_MAP = {
    "modern":   ("grounded-approach", "grounded-modern.lp"),
    "jakob":    ("grounded-approach", "grounded-jakob.lp"),
    "sa":       ("strongly-admissible-approach", "strongly-admissible.lp"),
    "apx-sa":   ("strongly-admissible-approach", "aspartix-strongly-admissible.lp")
}
SHARED = ["enf.lp", "af.lp"]

def set_high_priority():
    if psutil:
        p = psutil.Process(os.getpid())
        p.nice(psutil.HIGH_PRIORITY_CLASS)
    if sys.platform != "win32":
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (resource.RLIM_INFINITY, resource.RLIM_INFINITY))

def extract_stats(stats):
    choices, conflicts = 0.0, 0.0
    try:
        choices = float(stats.get('summary', {}).get('search', {}).get('choices', 0))
        conflicts = float(stats.get('summary', {}).get('search', {}).get('conflicts', 0))
    except Exception:
        pass

    if choices == 0.0 and conflicts == 0.0:
        solvers = stats.get('solving', {}).get('solvers', [])
        if isinstance(solvers, dict):
            choices = float(solvers.get('choices', 0))
            conflicts = float(solvers.get('conflicts', 0))
        elif isinstance(solvers, list):
            for s in solvers:
                if isinstance(s, dict):
                    choices += float(s.get('choices', 0))
                    conflicts += float(s.get('conflicts', 0))
    return choices, conflicts

def run_bench():
    parser = argparse.ArgumentParser(description="AF Enforcement Benchmark Suite")
    for key in LOGIC_MAP.keys():
        parser.add_argument(
            f"--{key}",
            dest=key.replace("-", "_"),
            action="store_true",
            help=f"Run the {key} logic variant"
        )

    parser.add_argument("-r", "--repetitions", type=int, default=1, help="Number of repeated runs per selected approach")
    parser.add_argument("-p", "--prune", action="store_true", help="Use pruning logic from prune.lp when available")
    parser.add_argument("--show-models", action="store_true", help="Print the optimal deletion set from the last run")
    parser.add_argument("--modattdel", action="store_true", help="Calculate the ModAttDel score")

    parser.add_argument("--beast-mode", action="store_true", help="Use all CPU cores and aggressive solver settings")
    parser.add_argument("--max-resources", action="store_true", help="Increase process priority and resource limits")
    parser.add_argument("--debug", action="store_true", help="Enable debug-oriented behavior")
    
    args = parser.parse_args()

    selected = [k for k in LOGIC_MAP if getattr(args, k.replace("-", "_"))]
    if not selected: selected = list(LOGIC_MAP.keys())
    
    if args.beast_mode or args.max_resources: 
        set_high_priority()
    
    print(f"{'Approach':<10} | {'Opt':<4} | {'Rules':<8} | {'Choices':<10} | {'Conflicts':<10} | {'Time'}")
    print("-" * 105)

    for key in selected:
        folder, logic_file = LOGIC_MAP[key]
        logic_path = os.path.join(folder, logic_file)
        threads = str(multiprocessing.cpu_count()) if args.beast_mode else "1"
        
        total_time, total_rules, total_choices_agg, total_conflicts_agg = 0, 0, 0, 0
        final_opt_val = "N/A"
        optimal_atoms = "None found"

        for i in range(args.repetitions):
            # enforcement phase
            ctl = clingo.Control(["0", "--stats=2", f"--parallel-mode={threads}"])
            if args.beast_mode:
                try: ctl.configuration.solve.competition = "yes"
                except: pass

            try:
                ctl.load(logic_path)
                min_path = os.path.join(folder, "minimize.lp")
                if os.path.exists(min_path): ctl.load(min_path)
                for s in SHARED:
                    if os.path.exists(s): ctl.load(s)
                
                if args.modattdel and os.path.exists("attack_enf.lp"):
                    ctl.load("attack_enf.lp")
                    ctl.add("base", [], "#show attack_enf/1.")

                ctl.add("base", [], "#show att_to_remove/2.")
                
                if args.prune and os.path.exists("prune.lp"): ctl.load("prune.lp")
                else:
                    if os.path.exists("unpruned.lp"): ctl.load("unpruned.lp")
                    else: ctl.add("base", [], "rArg(X) :- arg(X).\nrAtt(X,Y) :- att(X,Y).")

                ctl.ground([("base", [])])
                start = time.perf_counter()
                
                opt_val = 0
                is_unattacked = True
                with ctl.solve(yield_=True) as h:
                    for m in h:
                        opt_val = m.cost[0] if m.cost else 0
                        if args.modattdel:
                            if any(s.name == "attack_enf" for s in m.symbols(shown=True)):
                                is_unattacked = False

                        if args.show_models and i == args.repetitions - 1:
                            syms = m.symbols(shown=True)
                            if not syms: 
                                syms = [s for s in m.symbols(atoms=True) if s.name == "att_to_remove"]
                            optimal_atoms = " ".join([str(s) for s in syms]) if syms else "None (Cost 0)"
                
                end = time.perf_counter()
                total_time += (end - start)
                
                stats = ctl.statistics
                total_rules = float(stats.get('problem', {}).get('lp', {}).get('rules', 0))
                c1, conf1 = extract_stats(stats)
                total_choices_agg += c1
                total_conflicts_agg += conf1
                
                final_opt_val = opt_val

                # denial phase
                if args.modattdel and opt_val == 0:
                    if is_unattacked:
                        final_opt_val = "-inf"
                    else:
                        ctl_deny = clingo.Control(["0", "--stats=2", f"--parallel-mode={threads}"])
                        if args.beast_mode:
                            try: ctl_deny.configuration.solve.competition = "yes"
                            except: pass

                        deny_folder, deny_file = LOGIC_MAP["modern"]
                        deny_logic_path = os.path.join(deny_folder, deny_file)
                        
                        ctl_deny.load(deny_logic_path)
                        for s in SHARED:
                            if os.path.exists(s): ctl_deny.load(s)
                        
                        if args.prune and os.path.exists("prune.lp"): ctl_deny.load("prune.lp")
                        else:
                            if os.path.exists("unpruned.lp"): ctl_deny.load("unpruned.lp")
                            else: ctl_deny.add("base", [], "rArg(X) :- arg(X).\nrAtt(X,Y) :- att(X,Y).")

                        deny_min_path = os.path.join(deny_folder, "minimize_deny.lp")
                        if os.path.exists(deny_min_path): ctl_deny.load(deny_min_path)

                        ctl_deny.ground([("base", [])])
                        
                        start_deny = time.perf_counter()
                        opt_deny = 0
                        with ctl_deny.solve(yield_=True) as h_deny:
                            for m_deny in h_deny:
                                opt_deny = m_deny.cost[0] if m_deny.cost else 0
                        end_deny = time.perf_counter()
                        
                        total_time += (end_deny - start_deny)
                        final_opt_val = -opt_deny

                        c2, conf2 = extract_stats(ctl_deny.statistics)
                        total_choices_agg += c2
                        total_conflicts_agg += conf2

            except Exception as e:
                print(f"Error executing {key}: {e}")
                break

        avg_time = ((total_time) * 1000) / args.repetitions if args.repetitions > 1 else total_time
        time_display = f"{avg_time:.4f} ms" if args.repetitions > 1 else f"{avg_time:.6f} s"

        print(f"{key:<10} | {final_opt_val:<4} | {int(total_rules):<8} | {int(total_choices_agg / args.repetitions):<10} | {int(total_conflicts_agg / args.repetitions):<10} | {time_display}")
        
        if args.show_models:
            print(f"   >>> {key} Optimal Deletions: {optimal_atoms}\n")

if __name__ == "__main__":
    run_bench()