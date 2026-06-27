import clingo
import os
import sys
import time
import csv
import json
import argparse
import multiprocessing
import platform
from datetime import datetime

try:
    import psutil
except ImportError:
    psutil = None

TIMEOUT_S = 300  # 5 minutes
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(os.path.dirname(SCRIPT_DIR))  # current-best-solution
AF_DIR = os.path.join(SCRIPT_DIR, "AFs")
OUTPUT_DIR = os.path.join(SCRIPT_DIR, "results")

APPROACHES = {
    "modern": (os.path.join(BASE_DIR, "grounded-approach"), "grounded-modern.lp", "minimize.lp"),
    "sa":     (os.path.join(BASE_DIR, "strongly-admissible-approach"), "strongly-admissible.lp", "minimize.lp"),
}

GROUNDED_LP = os.path.join(SCRIPT_DIR, "grounded.lp")
COMPLETE_LP = os.path.join(SCRIPT_DIR, "complete.lp")
PRUNE_LP = os.path.join(BASE_DIR, "prune.lp")
UNPRUNED_LP = os.path.join(BASE_DIR, "unpruned.lp")

def build_configs(approaches, pruning):
    """Build list of config strings from selected approaches and pruning modes."""
    prune_modes = []
    if pruning in ("both", "prune"):
        prune_modes.append("prune")
    if pruning in ("both", "noprune"):
        prune_modes.append("noprune")
    return [f"{a}_{p}" for a in approaches for p in prune_modes]


def _safe_int(val):
    try:
        return int(float(val)) if val is not None else None
    except (TypeError, ValueError):
        return None


def _safe_float(val):
    try:
        return float(val) if val is not None else None
    except (TypeError, ValueError):
        return None


def _median(vals):
    """Median of numeric values, skipping None."""
    clean = sorted(v for v in vals if v is not None)
    if not clean:
        return None
    n = len(clean)
    if n % 2 == 1:
        return clean[n // 2]
    return (clean[n // 2 - 1] + clean[n // 2]) / 2


def _mean(vals):
    """Mean of numeric values, skipping None."""
    clean = [v for v in vals if v is not None]
    return sum(clean) / len(clean) if clean else None


def _std(vals):
    """Sample standard deviation, skipping None."""
    clean = [v for v in vals if v is not None]
    if len(clean) < 2:
        return None
    m = sum(clean) / len(clean)
    return (sum((x - m) ** 2 for x in clean) / (len(clean) - 1)) ** 0.5


def _min_val(vals):
    """Min of numeric values, skipping None."""
    clean = [v for v in vals if v is not None]
    return min(clean) if clean else None


def _max_val(vals):
    """Max of numeric values, skipping None."""
    clean = [v for v in vals if v is not None]
    return max(clean) if clean else None


_STAT_FUNCS = [("median", _median), ("mean", _mean), ("std", _std),
               ("min", _min_val), ("max", _max_val)]

_INT_KEYS = {"rules", "bodies", "atoms", "variables",
             "choices", "conflicts", "restarts",
             "propagations", "nogoods", "backjumps",
             "models_enumerated"}

_SCORE_KEYS = {"opt_value", "deny_score"}


def _solver_dict(stats):
    """Return the first/only solver stats dict, or {}."""
    solvers = stats.get("solving", {}).get("solvers", {})
    if isinstance(solvers, list):
        return solvers[0] if solvers else {}
    if isinstance(solvers, dict):
        return solvers
    return {}


def extract_stats(stats):
    """Extract all available statistics from clingo's statistics dict."""
    result = {
        # grounding / problem
        "rules": None, "atoms": None, "bodies": None, "variables": None,
        # search
        "choices": None, "conflicts": None, "restarts": None,
        # deep solver
        "propagations": None, "nogoods": None, "backjumps": None,
        # timing & models
        "cpu_time_s": None, "models_enumerated": None,
    }

    # --- problem / grounding stats ---
    try:
        lp = stats.get("problem", {}).get("lp", {})
        result["rules"]     = _safe_int(lp.get("rules"))
        result["atoms"]     = _safe_int(lp.get("atoms"))
        result["bodies"]    = _safe_int(lp.get("bodies"))
        result["variables"] = _safe_int(lp.get("variables"))
    except Exception:
        pass

    try:
        search = stats.get("summary", {}).get("search", {})
        result["choices"]   = _safe_int(search.get("choices"))
        result["conflicts"] = _safe_int(search.get("conflicts"))
        result["restarts"]  = _safe_int(search.get("restarts"))
    except Exception:
        pass

    try:
        s = _solver_dict(stats)
        if s:
            if result["choices"] is None:
                result["choices"]   = _safe_int(s.get("choices"))
            if result["conflicts"] is None:
                result["conflicts"] = _safe_int(s.get("conflicts"))
            if result["restarts"] is None:
                result["restarts"]  = _safe_int(s.get("restarts"))

            result["propagations"] = _safe_int(s.get("propagations"))
            result["backjumps"]    = _safe_int(s.get("backjumps") or s.get("backtracks"))

            lits = s.get("lits", {})
            if isinstance(lits, dict):
                result["nogoods"] = _safe_int(lits.get("learned"))
    except Exception:
        pass

    try:
        cpu = stats.get("summary", {}).get("times", {}).get("cpu")
        result["cpu_time_s"] = _safe_float(cpu)
    except Exception:
        pass

    try:
        result["models_enumerated"] = _safe_int(
            stats.get("summary", {}).get("models", {}).get("enumerated")
        )
    except Exception:
        pass

    return result


def parse_af_file(af_path):
    """Parse ICCMA .af file and return (arg_names_list, attacks_list)."""
    args_list = []
    num_args = 0
    attack_lines = []
    has_names = False

    with open(af_path, "r") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if line.startswith("p af"):
                parts = line.split()
                if len(parts) >= 3:
                    num_args = int(parts[2])
                continue
            if line.startswith("#"):
                name = line[1:].strip()
                args_list.append(name)
                has_names = True
            else:
                attack_lines.append(line)

    if not has_names:
        args_list = [f"a{i}" for i in range(1, num_args + 1)]

    attacks = []
    for line in attack_lines:
        parts = line.split()
        if len(parts) == 2:
            try:
                a_idx = int(parts[0])
                b_idx = int(parts[1])
                attacks.append((args_list[a_idx - 1], args_list[b_idx - 1]))
            except (ValueError, IndexError):
                pass
    return args_list, attacks


def build_af_facts(args_list, attacks):
    """Build clingo fact string for an AF."""
    lines = []
    for name in args_list:
        lines.append(f"arg({name}).")
    for a, b in attacks:
        lines.append(f"att({a}, {b}).")
    return "\n".join(lines)


def analyze_af_structure(args_list, attacks):
    """Compute structural graph metrics from an AF.

    Returns a dict with:
      self_attacks, avg_in_degree, avg_out_degree, max_in_degree,
      max_out_degree, isolated_args, density,
      num_sccs, largest_scc_size, args_in_cycles
    """
    n = len(args_list)
    arg_set = set(args_list)
    in_deg  = {a: 0 for a in args_list}
    out_deg = {a: 0 for a in args_list}
    adj     = {a: [] for a in args_list}
    self_attacks = 0

    for src, dst in attacks:
        if src in arg_set and dst in arg_set:
            out_deg[src] += 1
            in_deg[dst]  += 1
            adj[src].append(dst)
            if src == dst:
                self_attacks += 1

    in_degrees  = list(in_deg.values())
    out_degrees = list(out_deg.values())
    avg_in  = sum(in_degrees)  / n if n else 0.0
    avg_out = sum(out_degrees) / n if n else 0.0
    max_in  = max(in_degrees,  default=0)
    max_out = max(out_degrees, default=0)
    isolated = sum(1 for a in args_list if in_deg[a] == 0 and out_deg[a] == 0)

    max_possible = n * (n - 1) if n > 1 else 1
    density = len(attacks) / max_possible

    index_counter = [0]
    stack         = []
    lowlinks      = {}
    index_map     = {}
    on_stack      = {}
    sccs          = []

    def strongconnect(root):
        work = [(root, iter(adj[root]))]
        index_map[root] = lowlinks[root] = index_counter[0]
        index_counter[0] += 1
        stack.append(root)
        on_stack[root] = True

        while work:
            v, neighbors = work[-1]
            try:
                w = next(neighbors)
                if w not in index_map:
                    index_map[w] = lowlinks[w] = index_counter[0]
                    index_counter[0] += 1
                    stack.append(w)
                    on_stack[w] = True
                    work.append((w, iter(adj[w])))
                elif on_stack.get(w):
                    lowlinks[v] = min(lowlinks[v], index_map[w])
            except StopIteration:
                work.pop()
                if work:
                    parent = work[-1][0]
                    lowlinks[parent] = min(lowlinks[parent], lowlinks[v])
                if lowlinks[v] == index_map[v]:
                    scc = []
                    while True:
                        w = stack.pop()
                        on_stack[w] = False
                        scc.append(w)
                        if w == v:
                            break
                    sccs.append(scc)

    for v in args_list:
        if v not in index_map:
            strongconnect(v)

    num_sccs       = len(sccs)
    largest_scc    = max((len(s) for s in sccs), default=0)
    args_in_cycles = sum(len(s) for s in sccs if len(s) > 1)

    return {
        "self_attacks":    self_attacks,
        "avg_in_degree":   round(avg_in, 4),
        "avg_out_degree":  round(avg_out, 4),
        "max_in_degree":   max_in,
        "max_out_degree":  max_out,
        "isolated_args":   isolated,
        "density":         round(density, 6),
        "num_sccs":        num_sccs,
        "largest_scc_size": largest_scc,
        "args_in_cycles":  args_in_cycles,
    }


def compute_grounded(af_facts):
    """Compute the grounded extension of an AF. Returns set of argument names."""
    ctl = clingo.Control(["0"])
    ctl.add("base", [], af_facts)
    ctl.add("base", [], "#show in/1.")
    ctl.load(GROUNDED_LP)
    ctl.ground([("base", [])])

    grounded = set()
    with ctl.solve(yield_=True) as handle:
        for model in handle:
            for sym in model.symbols(shown=True):
                if sym.name == "in" and len(sym.arguments) == 1:
                    grounded.add(str(sym.arguments[0]))
            break
    return grounded


def compute_complete_extensions(af_facts, max_models=10, timeout_s=60):
    """Compute up to max_models complete extensions. Returns list of sets."""
    ctl = clingo.Control([f"{max_models}"])
    ctl.add("base", [], af_facts)
    ctl.add("base", [], "#show in/1.")
    ctl.load(COMPLETE_LP)
    ctl.ground([("base", [])])

    extensions = []

    def on_model(model):
        ext = set()
        for sym in model.symbols(shown=True):
            if sym.name == "in" and len(sym.arguments) == 1:
                ext.add(str(sym.arguments[0]))
        extensions.append(ext)

    handle = ctl.solve(on_model=on_model, async_=True)
    handle.wait(timeout_s)
    handle.cancel()
    return extensions


def classify_arguments(args_list, grounded, complete_extensions):
    """Classify arguments into three categories."""
    in_any_complete = set()
    for ext in complete_extensions:
        in_any_complete.update(ext)

    in_grounded = [a for a in args_list if a in grounded]
    in_complete_only = [a for a in args_list if a in in_any_complete and a not in grounded]
    rejected = [a for a in args_list if a not in in_any_complete]

    return in_grounded, in_complete_only, rejected


def select_test_args(in_grounded, in_complete_only, rejected):
    """Select one representative from each category."""
    import random
    test_args = []
    if in_grounded:
        test_args.append((random.choice(in_grounded), "grounded"))
    if in_complete_only:
        test_args.append((random.choice(in_complete_only), "complete_only"))
    if rejected:
        test_args.append((random.choice(rejected), "rejected"))
    return test_args


def build_enf_fact(arg_name):
    return f"enf({arg_name})."


def generate_cycle_ladder(layers):
    """Generate a parameterized Cycle-Ladder AF.

    Total arguments = (layers * 2) + 1 target.
    Returns (args_list, attacks) in the same format as parse_af_file.
    """
    args_list = ["target"]
    attacks = []

    for i in range(1, layers + 1):
        args_list.extend([f"a{i}", f"b{i}"])

    for i in range(1, layers + 1):
        attacks.append((f"a{i}", f"b{i}"))
        attacks.append((f"b{i}", f"a{i}"))

    for i in range(1, layers):
        attacks.append((f"a{i}", f"a{i+1}"))
        attacks.append((f"a{i}", f"b{i+1}"))
        attacks.append((f"b{i}", f"a{i+1}"))
        attacks.append((f"b{i}", f"b{i+1}"))

    attacks.append((f"a{layers}", "target"))
    attacks.append((f"b{layers}", "target"))

    return args_list, attacks


def run_enforcement(af_facts, enf_fact, approach_key, use_pruning, timeout_s=TIMEOUT_S, seed=None, clingo_randomize=False, clingo_random_freq=0.05, clingo_threads=1):
    """Run a single enforcement solve.

    Args:
      clingo_randomize: Enable Clingo solver randomization
      clingo_random_freq: Random frequency for Clingo (default 0.05 = 5%)

    Returns dict with:
      wall_time_s, grounding_time_s, solving_time_s,
      rules, atoms, choices, conflicts,
      opt_value, timed_out
    """
    folder, logic_file, minimize_file = APPROACHES[approach_key]
    logic_path = os.path.join(folder, logic_file)
    min_path = os.path.join(folder, minimize_file)

    result = {
        "wall_time_s": None, "grounding_time_s": None, "solving_time_s": None,
        # grounding stats
        "rules": None, "atoms": None, "bodies": None, "variables": None,
        # search stats
        "choices": None, "conflicts": None, "restarts": None,
        # deep solver stats
        "propagations": None, "nogoods": None, "backjumps": None,
        # timing & model count
        "cpu_time_s": None, "models_enumerated": None,
        "opt_value": None, "timed_out": True,
        # deny phase (Phase 2)
        "deny_score": None, "deny_wall_time_s": None, "deny_timed_out": False,
    }

    clingo_args = ["0", "--stats=2"]
    if clingo_threads is None:
        clingo_threads = 1
    if clingo_threads < 0:
        clingo_threads = multiprocessing.cpu_count()
    clingo_args.append(f"--parallel-mode={clingo_threads}")
    if clingo_randomize:
        clingo_args += [f"--seed={seed if seed is not None else 0}", f"--rand-freq={clingo_random_freq}"]
    elif seed is not None:
        clingo_args += [f"--seed={seed}"]
    ctl = clingo.Control(clingo_args)

    try:
        ctl.load(logic_path)
        if os.path.exists(min_path):
            ctl.load(min_path)

        ctl.add("base", [], af_facts)
        ctl.add("base", [], enf_fact)

        if use_pruning and os.path.exists(PRUNE_LP):
            ctl.load(PRUNE_LP)
        else:
            ctl.load(UNPRUNED_LP)

        ctl.add("base", [], "#show att_to_remove/2.")

        ground_start = time.perf_counter()
        ctl.ground([("base", [])])
        ground_end = time.perf_counter()
        grounding_time = ground_end - ground_start

        opt_val = [None]

        def on_model(model):
            opt_val[0] = model.cost[0] if model.cost else 0

        remaining_timeout = timeout_s - grounding_time
        if remaining_timeout <= 0:
            result["wall_time_s"]     = grounding_time
            result["grounding_time_s"] = grounding_time
            result["solving_time_s"]  = 0.0
            result["opt_value"]       = opt_val[0]
            result["timed_out"]       = True
            return result

        solve_start = time.perf_counter()
        handle = ctl.solve(on_model=on_model, async_=True)
        finished = handle.wait(remaining_timeout)

        if not finished:
            handle.cancel()
            solve_end = time.perf_counter()
            result["wall_time_s"]     = solve_end - ground_start
            result["grounding_time_s"] = grounding_time
            result["solving_time_s"]  = solve_end - solve_start
            result["opt_value"]       = opt_val[0]
            result["timed_out"]       = True
            try:
                _s = extract_stats(ctl.statistics)
                result.update({k: v for k, v in _s.items() if v is not None})
            except Exception:
                pass
            return result

        solve_end = time.perf_counter()

        _s = extract_stats(ctl.statistics)

        result["wall_time_s"]      = solve_end - ground_start
        result["grounding_time_s"] = grounding_time
        result["solving_time_s"]   = solve_end - solve_start
        result["opt_value"]        = opt_val[0]
        result["timed_out"]        = False
        result.update(_s)

        if opt_val[0] is not None and opt_val[0] == 0:
            enf_arg = enf_fact.strip().rstrip(".")[4:-1]  # "enf(X)." -> "X"
            is_unattacked = f", {enf_arg})." not in af_facts and f",{enf_arg})." not in af_facts

            if is_unattacked:
                result["deny_score"] = float("-inf")
            else:
                deny_path = os.path.join(folder, "minimize_deny.lp")
                deny_logic_path = logic_path
                if approach_key == "sa":
                    deny_logic_path = os.path.join(BASE_DIR, "grounded-approach", "grounded-modern.lp")
                    deny_path = os.path.join(BASE_DIR, "grounded-approach", "minimize_deny.lp")
                if os.path.exists(deny_path):
                    try:
                        deny_args = ["0", "--stats=2"]
                        if seed is not None:
                            deny_args += [f"--seed={seed}", "--rand-freq=0.05"]
                        ctl_deny = clingo.Control(deny_args)
                        ctl_deny.load(deny_logic_path)
                        ctl_deny.load(deny_path)
                        ctl_deny.add("base", [], af_facts)
                        ctl_deny.add("base", [], enf_fact)
                        if use_pruning and os.path.exists(PRUNE_LP):
                            ctl_deny.load(PRUNE_LP)
                        else:
                            ctl_deny.load(UNPRUNED_LP)
                        ctl_deny.add("base", [], "#show att_to_remove/2.")
                        ctl_deny.ground([("base", [])])

                        deny_opt = [None]
                        def on_deny_model(model):
                            deny_opt[0] = model.cost[0] if model.cost else 0

                        deny_start = time.perf_counter()
                        deny_handle = ctl_deny.solve(on_model=on_deny_model, async_=True)
                        deny_finished = deny_handle.wait(timeout_s)
                        deny_end = time.perf_counter()

                        if not deny_finished:
                            deny_handle.cancel()
                            result["deny_timed_out"] = True
                            result["deny_wall_time_s"] = deny_end - deny_start
                        else:
                            result["deny_wall_time_s"] = deny_end - deny_start
                            if deny_opt[0] is not None:
                                result["deny_score"] = -deny_opt[0]
                    except Exception as e:
                        print(f"  Deny error in {approach_key}: {e}", file=sys.stderr)

        return result

    except Exception as e:
        print(f"  Error in {approach_key} (prune={use_pruning}): {e}", file=sys.stderr)
        return result


def get_af_arg_count(af_path):
    """Quick count of arguments in an .af file."""
    with open(af_path, "r") as f:
        for line in f:
            line = line.strip()
            if line.startswith("p af"):
                parts = line.split()
                if len(parts) >= 3:
                    return int(parts[2])
            if line.startswith("#"):
                break
    count = 0
    with open(af_path, "r") as f:
        for line in f:
            if line.strip().startswith("#"):
                count += 1
    return count


def get_af_attack_count(af_path):
    """Quick count of attacks in an .af file."""
    count = 0
    with open(af_path, "r") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if line.startswith("p af") or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) == 2:
                count += 1
    return count


def _run_synthetic(spec, timeout_s, output_path, consecutive_timeout_limit, repeats=1, configs=None, clingo_randomize=False, clingo_random_freq=0.05, clingo_threads=1):
    """Run benchmark on synthetic cycle-ladder graphs.

    spec: "START:END:STEP" for layer counts, e.g. "5:30:5"
    repeats: number of repetitions per layer count (results are averaged)
    configs: list of config strings like ["modern_prune", "sa_noprune"]
    """
    if configs is None:
        configs = build_configs(list(APPROACHES.keys()), "both")
    parts = spec.split(":")
    if len(parts) != 3:
        print("ERROR: --synthetic format must be START:END:STEP (e.g. 5:30:5)", file=sys.stderr)
        sys.exit(1)
    start, end, step = int(parts[0]), int(parts[1]), int(parts[2])
    layer_counts = list(range(start, end + 1, step))

    approaches_used = sorted(set(c.rsplit('_', 1)[0] for c in configs))
    prune_modes_used = sorted(set(c.rsplit('_', 1)[1] for c in configs))
    print(f"Synthetic cycle-ladder benchmark: layers {start} to {end} step {step}")
    print(f"  → {len(layer_counts)} graphs, layer counts: {layer_counts}")
    print(f"  Repeats: {repeats} | Timeout: {timeout_s}s | Approaches: {approaches_used} | Pruning: {prune_modes_used}")
    print(f"  Configs: {configs}")
    print(f"{'='*90}")

    _numeric_keys = [
        "wall_time_s", "grounding_time_s", "solving_time_s", "cpu_time_s",
        "rules", "bodies", "atoms", "variables",
        "choices", "conflicts", "restarts",
        "propagations", "nogoods", "backjumps",
        "models_enumerated", "opt_value",
        "deny_score", "deny_wall_time_s",
    ]

    metric_suffixes = []
    for key in _numeric_keys:
        for stat_name, _ in _STAT_FUNCS:
            metric_suffixes.append(f"{stat_name}_{key}")
    metric_suffixes.extend(["timed_out", "deny_timed_out"])

    columns = ["Layers", "Arg_Count", "Attack_Count", "Repeats"]
    for cfg in configs:
        for suf in metric_suffixes:
            columns.append(f"{cfg}_{suf}")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if output_path:
        csv_path = output_path
    else:
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        csv_path = os.path.join(OUTPUT_DIR, f"benchmark_synthetic_{timestamp}.csv")

    csv_file = open(csv_path, "w", newline="")
    writer = csv.DictWriter(csv_file, fieldnames=columns)
    writer.writeheader()
    csv_file.flush()
    print(f"Streaming results to: {csv_path}")

    results_count = 0
    consecutive_full_timeouts = 0

    def ff(v):   return f"{v:.6f}" if v is not None else "N/A"
    def fi(v):   return f"{v:.0f}" if v is not None else "N/A"
    def ff1(v):  return f"{v:.1f}" if v is not None else "N/A"

    try:
        for idx, layers in enumerate(layer_counts):
            args_list, attacks = generate_cycle_ladder(layers)
            af_facts = build_af_facts(args_list, attacks)
            enf_fact = build_enf_fact("target")

            arg_count = len(args_list)
            attack_count = len(attacks)

            print(f"\n[{idx+1}/{len(layer_counts)}] cycle_ladder layers={layers} "
                  f"({arg_count} args, {attack_count} atts) x{repeats} reps")

            config_runs = {cfg: [] for cfg in configs}
            all_timed_out = True

            for rep in range(1, repeats + 1):
                print(f"  rep {rep}/{repeats}:", end="", flush=True)

                for cfg in configs:
                    approach, prune_mode = cfg.rsplit('_', 1)
                    use_prune = prune_mode == 'prune'

                    res = run_enforcement(af_facts, enf_fact, approach, use_prune, timeout_s, seed=rep,
                                        clingo_randomize=clingo_randomize, clingo_random_freq=clingo_random_freq, clingo_threads=clingo_threads)
                    config_runs[cfg].append(res)

                    if res["timed_out"]:
                        print(f" {cfg}=T/O", end="", flush=True)
                    else:
                        all_timed_out = False
                        deny_info = ""
                        if res["deny_score"] is not None:
                            deny_info = f" deny={res['deny_score']}"
                        elif res["deny_timed_out"]:
                            deny_info = " deny=T/O"
                        print(f" {cfg}={res['wall_time_s']:.3f}s{deny_info}", end="", flush=True)

                print()

            row = {
                "Layers": layers,
                "Arg_Count": arg_count,
                "Attack_Count": attack_count,
                "Repeats": repeats,
            }

            for cfg in configs:
                runs = config_runs[cfg]
                timeouts = sum(1 for r in runs if r["timed_out"])
                deny_timeouts = sum(1 for r in runs if r.get("deny_timed_out"))

                for key in _numeric_keys:
                    vals = [r.get(key) for r in runs]
                    for stat_name, stat_func in _STAT_FUNCS:
                        val = stat_func(vals)
                        col = f"{cfg}_{stat_name}_{key}"
                        if key in _INT_KEYS:
                            row[col] = fi(val)
                        elif key in _SCORE_KEYS:
                            row[col] = ff1(val)
                        else:
                            row[col] = ff(val)

                row[f"{cfg}_timed_out"] = timeouts
                row[f"{cfg}_deny_timed_out"] = deny_timeouts

            print(f"  median wall: ", end="")
            for cfg in configs:
                v = row[f"{cfg}_median_wall_time_s"]
                to = row[f"{cfg}_timed_out"]
                print(f" {cfg}={v}" + (f" ({to}T/O)" if to else ""), end="")
            print()

            writer.writerow(row)
            csv_file.flush()
            results_count += 1

            if all_timed_out:
                consecutive_full_timeouts += 1
                print(f"  >>> ALL timed out ({consecutive_full_timeouts}/{consecutive_timeout_limit} consecutive)")
                if consecutive_full_timeouts >= consecutive_timeout_limit:
                    print(f"\n{'='*90}")
                    print(f"STOPPING: {consecutive_timeout_limit} consecutive layers where ALL approaches timed out.")
                    break
            else:
                consecutive_full_timeouts = 0

    except KeyboardInterrupt:
        print(f"\n\n[INTERRUPTED] Caught Ctrl+C — saving {results_count} completed rows...")

    finally:
        csv_file.close()

    print(f"\n{'='*90}")
    print(f"Done. {results_count} synthetic graphs benchmarked ({repeats} reps each).")
    print(f"Results saved to: {csv_path}")


def load_config():
    """Load config.json from the script directory. Returns dict or {}."""
    config_path = os.path.join(SCRIPT_DIR, "config.json")
    if os.path.exists(config_path):
        with open(config_path, "r") as f:
            cfg = json.load(f)
        print(f"Loaded config from: {config_path}")
        return cfg
    return {}


def _boost_priority():
    """Try to set this process to high priority for more consistent benchmarks."""
    try:
        if psutil:
            p = psutil.Process(os.getpid())
            if platform.system() == "Windows":
                p.nice(psutil.HIGH_PRIORITY_CLASS)
            else:
                p.nice(-10)
            print(f"Process priority elevated to HIGH (PID {os.getpid()})")
        else:
            if platform.system() != "Windows":
                os.nice(-10)
                print(f"Process nice set to -10 (PID {os.getpid()})")
    except (PermissionError, OSError) as e:
        print(f"Could not elevate priority (run as admin?): {e}")


def main():
    _boost_priority()
    cfg = load_config()

    parser = argparse.ArgumentParser(
        description="Real-world AF Benchmark (easy-to-hard). "
                    "Settings are read from config.json; CLI flags override them."
    )
    parser.add_argument("--config", type=str, default=None,
                        help="Path to config JSON (default: config.json next to script)")
    parser.add_argument("--max-afs", type=int, default=None,
                        help="Limit number of AFs to test (for quick runs)")
    parser.add_argument("--timeout", type=int, default=None,
                        help=f"Timeout per solve in seconds (default: {TIMEOUT_S})")
    parser.add_argument("--seed", type=int, default=None,
                        help="Random seed for test arg selection")
    parser.add_argument("--output", type=str, default=None,
                        help="Output CSV path (default: auto-generated)")
    parser.add_argument("--skip-classification-timeout", type=int, default=None,
                        help="Timeout for pre-computing complete extensions (s)")
    parser.add_argument("--consecutive-timeout-limit", type=int, default=None,
                        help="Stop after N consecutive AFs where ALL approaches timeout")
    parser.add_argument("--synthetic", type=str, default=None, metavar="START:END:STEP",
                        help="Run synthetic cycle-ladder graphs instead of real AFs. "
                             "Format: START:END:STEP for layer counts, e.g. 5:30:5")
    parser.add_argument("--repeat", type=int, default=None,
                        help="Repetitions per synthetic graph")
    parser.add_argument("--first-afs", type=int, default=None,
                        help="Limit benchmark to first X AFs (alias for max_afs)")
    parser.add_argument("--approaches", nargs="+", default=None,
                        choices=list(APPROACHES.keys()),
                        help=f"Which approaches to benchmark. Choices: {list(APPROACHES.keys())}")
    parser.add_argument("--pruning", type=str, default=None,
                        choices=["both", "prune", "noprune"],
                        help="Pruning mode: 'prune', 'noprune', or 'both'")
    args = parser.parse_args()

    # Load explicit config file if --config was given
    if args.config:
        with open(args.config, "r") as f:
            cfg = json.load(f)
        print(f"Loaded config from: {args.config}")

    # Resolve: CLI flag > config.json > hardcoded default
    def pick(cli_val, cfg_key, default):
        if cli_val is not None:
            return cli_val
        return cfg.get(cfg_key, default)

    timeout_s       = pick(args.timeout, "timeout", TIMEOUT_S)
    seed            = pick(args.seed, "seed", 42)
    max_afs         = pick(args.max_afs, "max_afs", None)
    if max_afs is None:
        max_afs = pick(args.first_afs, "first_afs", cfg.get("max_afs", None))
    output          = pick(args.output, "output", None)
    skip_cls_to     = pick(args.skip_classification_timeout, "skip_classification_timeout", 60)
    consec_to_limit = pick(args.consecutive_timeout_limit, "consecutive_timeout_limit", 3)
    synthetic       = pick(args.synthetic, "synthetic", None)
    repeat          = pick(args.repeat, "repeat", 3)
    approaches      = pick(args.approaches, "approaches", list(APPROACHES.keys()))
    pruning         = pick(args.pruning, "pruning", "both")
    clingo_randomize = cfg.get("clingo_randomize", False)
    clingo_random_freq = cfg.get("clingo_random_freq", 0.05)
    clingo_threads = cfg.get("clingo_threads", 1)

    import random
    random.seed(seed)

    configs = build_configs(approaches, pruning)
    if not configs:
        print("ERROR: No configurations selected. Check --approaches and --pruning.", file=sys.stderr)
        sys.exit(1)

    if synthetic:
        _run_synthetic(synthetic, timeout_s, output,
                       consec_to_limit, repeat, configs, clingo_randomize, clingo_random_freq, clingo_threads)
        return

    print("Scanning AFs/ folder...")
    af_files = [f for f in os.listdir(AF_DIR) if f.endswith(".af") and not f.endswith(".af.arg")]

    af_sizes = []
    for af_name in af_files:
        af_path = os.path.join(AF_DIR, af_name)
        arg_count = get_af_arg_count(af_path)
        attack_count = get_af_attack_count(af_path)
        af_sizes.append((attack_count, arg_count, af_name))

    af_sizes.sort(key=lambda x: (x[0], x[1], x[2]))

    if max_afs:
        af_sizes = af_sizes[:max_afs]

    approaches_used = sorted(set(c.rsplit('_', 1)[0] for c in configs))
    prune_modes_used = sorted(set(c.rsplit('_', 1)[1] for c in configs))
    print(f"Found {len(af_sizes)} AFs, attack range: {af_sizes[0][0]} - {af_sizes[-1][0]}")
    print(f"Timeout: {timeout_s}s | Approaches: {approaches_used} | Pruning: {prune_modes_used}")
    print(f"Configs: {configs}")
    print(f"Stop condition: {consec_to_limit} consecutive AFs where ALL approaches T/O")
    print(f"{'='*90}")

    af_struct_cols = [
        "Self_Attacks", "Avg_In_Degree", "Avg_Out_Degree",
        "Max_In_Degree", "Max_Out_Degree", "Isolated_Args",
        "Density", "Num_SCCs", "Largest_SCC_Size", "Args_In_Cycles",
        "Grounded_Size", "Complete_Exts_Found",
    ]

    _rw_numeric_keys = [
        "wall_time_s", "grounding_time_s", "solving_time_s", "cpu_time_s",
        "rules", "bodies", "atoms", "variables",
        "choices", "conflicts", "restarts",
        "propagations", "nogoods", "backjumps",
        "models_enumerated", "opt_value",
        "deny_score", "deny_wall_time_s",
    ]
    metric_suffixes = []
    for key in _rw_numeric_keys:
        for stat_name, _ in _STAT_FUNCS:
            metric_suffixes.append(f"{stat_name}_{key}")
    metric_suffixes.extend(["timeouts", "deny_timeouts"])
    metric_suffixes.extend(["grounded_time", "complete_only_time", "rejected_time"])

    columns = ["AF_Name", "Arg_Count", "Attack_Count", "Test_Cases_Run"] + af_struct_cols
    for cfg in configs:
        for suf in metric_suffixes:
            columns.append(f"{cfg}_{suf}")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if output:
        csv_path = output
    else:
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        csv_path = os.path.join(OUTPUT_DIR, f"benchmark_realworld_{timestamp}.csv")

    csv_file = open(csv_path, "w", newline="")
    writer = csv.DictWriter(csv_file, fieldnames=columns)
    writer.writeheader()
    csv_file.flush()
    print(f"Streaming results to: {csv_path}")

    results_count = 0
    consecutive_full_timeouts = 0

    try:
        for idx, (attack_count, arg_count, af_name) in enumerate(af_sizes):
            print(f"\n[{idx+1}/{len(af_sizes)}] {af_name} ({attack_count} atts, {arg_count} args)")

            af_path = os.path.join(AF_DIR, af_name)

            args_list, attacks = parse_af_file(af_path)
            af_facts = build_af_facts(args_list, attacks)

            af_struct = analyze_af_structure(args_list, attacks)

            print("  Computing grounded extension...", end=" ", flush=True)
            try:
                grounded = compute_grounded(af_facts)
                print(f"|grounded| = {len(grounded)}")
            except Exception as e:
                print(f"FAILED: {e}")
                grounded = set()

            print("  Computing complete extensions...", end=" ", flush=True)
            try:
                complete_exts = compute_complete_extensions(
                    af_facts, max_models=10, timeout_s=skip_cls_to
                )
                print(f"found {len(complete_exts)} extensions")
            except Exception as e:
                print(f"FAILED: {e}")
                complete_exts = [grounded] if grounded else []

            in_grounded, in_complete_only, rejected = classify_arguments(
                args_list, grounded, complete_exts
            )
            print(f"  Categories: grounded={len(in_grounded)}, complete_only={len(in_complete_only)}, rejected={len(rejected)}")

            test_args = select_test_args(in_grounded, in_complete_only, rejected)
            if not test_args:
                print("  SKIP: No valid test arguments found")
                continue

            print(f"  Test args: {[(a, c) for a, c in test_args]}")

            config_results = {cfg: [] for cfg in configs}
            category_results = {cfg: {} for cfg in configs}  # Track results by category
            all_timed_out = True

            for test_arg, category in test_args:
                enf_fact = build_enf_fact(test_arg)
                print(f"    enf({test_arg}) [{category}]:", end="", flush=True)

                for cfg in configs:
                    approach, prune_mode = cfg.rsplit('_', 1)
                    use_prune = prune_mode == 'prune'

                    res = run_enforcement(af_facts, enf_fact, approach, use_prune, timeout_s,
                                        clingo_randomize=clingo_randomize, clingo_random_freq=clingo_random_freq, clingo_threads=clingo_threads)
                    res["_category"] = category  # Tag result with category
                    config_results[cfg].append(res)
                    if category not in category_results[cfg]:
                        category_results[cfg][category] = []
                    category_results[cfg][category].append(res)

                    if res["timed_out"]:
                        print(f" {cfg}=T/O", end="", flush=True)
                    else:
                        all_timed_out = False
                        deny_info = ""
                        if res["deny_score"] is not None:
                            deny_info = f" deny={res['deny_score']}"
                        elif res["deny_timed_out"]:
                            deny_info = " deny=T/O"
                        print(f" {cfg}={res['wall_time_s']:.3f}s{deny_info}", end="", flush=True)

                print()

            row = {
                "AF_Name":     af_name,
                "Arg_Count":   arg_count,
                "Attack_Count": attack_count,
                "Test_Cases_Run": len(test_args),
                "Self_Attacks":       af_struct["self_attacks"],
                "Avg_In_Degree":      af_struct["avg_in_degree"],
                "Avg_Out_Degree":     af_struct["avg_out_degree"],
                "Max_In_Degree":      af_struct["max_in_degree"],
                "Max_Out_Degree":     af_struct["max_out_degree"],
                "Isolated_Args":      af_struct["isolated_args"],
                "Density":            af_struct["density"],
                "Num_SCCs":           af_struct["num_sccs"],
                "Largest_SCC_Size":   af_struct["largest_scc_size"],
                "Args_In_Cycles":     af_struct["args_in_cycles"],
                "Grounded_Size":      len(grounded),
                "Complete_Exts_Found": len(complete_exts),
            }

            for cfg in configs:
                runs = config_results[cfg]
                timeouts = sum(1 for r in runs if r["timed_out"])
                deny_timeouts = sum(1 for r in runs if r.get("deny_timed_out"))

                def fi(v):   return f"{v:.0f}" if v is not None else "N/A"
                def ff(v):   return f"{v:.6f}" if v is not None else "N/A"
                def ff1(v):  return f"{v:.1f}" if v is not None else "N/A"

                _timeout_defaults = {"wall_time_s": timeout_s, "solving_time_s": timeout_s}

                for key in _rw_numeric_keys:
                    default = _timeout_defaults.get(key)
                    vals = []
                    for r in runs:
                        v = r.get(key)
                        if v is not None:
                            vals.append(v)
                        elif default is not None:
                            vals.append(default)
                    for stat_name, stat_func in _STAT_FUNCS:
                        val = stat_func(vals)
                        col = f"{cfg}_{stat_name}_{key}"
                        if key in _INT_KEYS:
                            row[col] = fi(val)
                        elif key in _SCORE_KEYS:
                            row[col] = ff1(val)
                        else:
                            row[col] = ff(val)

                for category in ["grounded", "complete_only", "rejected"]:
                    if category in category_results[cfg] and category_results[cfg][category]:
                        cat_run = category_results[cfg][category][0]  # Usually just one per category
                        time_val = cat_run.get("wall_time_s")
                        if time_val is not None:
                            row[f"{cfg}_{category}_time"] = f"{time_val:.6f}"
                        else:
                            row[f"{cfg}_{category}_time"] = "T/O" if cat_run.get("timed_out") else "N/A"
                    else:
                        row[f"{cfg}_{category}_time"] = "N/A"

                row[f"{cfg}_timeouts"] = timeouts
                row[f"{cfg}_deny_timeouts"] = deny_timeouts

            writer.writerow(row)
            csv_file.flush()
            results_count += 1

            if all_timed_out:
                consecutive_full_timeouts += 1
                print(f"  >>> ALL timed out ({consecutive_full_timeouts}/{consec_to_limit} consecutive)")
                if consecutive_full_timeouts >= consec_to_limit:
                    print(f"\n{'='*90}")
                    print(f"STOPPING: {consec_to_limit} consecutive AFs where ALL approaches timed out.")
                    break
            else:
                consecutive_full_timeouts = 0

    except KeyboardInterrupt:
        print(f"\n\n[INTERRUPTED] Caught Ctrl+C — saving {results_count} completed rows...")

    finally:
        csv_file.close()

    print(f"\n{'='*90}")
    print(f"Done. {results_count} AFs benchmarked.")
    print(f"Results saved to: {csv_path}")


if __name__ == "__main__":
    main()
