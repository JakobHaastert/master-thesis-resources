"""Plot pruned modern vs pruned SA from benchmark CSV.

Features:
- fixed-size points (no graph-size encoding)
- plot mode flag: dots or lines
- y-axis scale flag: linear or log
"""

import argparse
import csv
import glob
import json
import os
import sys

import matplotlib.pyplot as plt
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def load_config(config_path=None):
    """Load config.json from script directory (or explicit path). Returns dict or {}."""
    if config_path is None:
        config_path = os.path.join(SCRIPT_DIR, "config.json")
    if os.path.exists(config_path):
        with open(config_path, "r") as f:
            cfg = json.load(f)
        print(f"Loaded config from: {config_path}")
        return cfg
    return {}


def parse_args():
    parser = argparse.ArgumentParser(
        description="Plot pruned modern vs SA runtimes. "
                    "Settings are read from config.json; CLI flags override them."
    )
    parser.add_argument(
        "csv_path",
        nargs="?",
        default=None,
        help="Path to benchmark CSV (default: latest in results/ folder)",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Path to config JSON (default: config.json next to script)",
    )
    parser.add_argument(
        "--scale",
        choices=["linear", "log"],
        default=None,
        help="Y-axis scale for runtime values (default: log)",
    )
    parser.add_argument(
        "--plot",
        choices=["dots", "lines", "cactus", "errorbar"],
        default=None,
        help="Plot style: dots (scatter), lines, cactus, or errorbar (mean±std) (default: dots)",
    )
    parser.add_argument(
        "--compare",
        choices=["approaches", "pruning", "sa_pruning"],
        default=None,
        help="What to compare: approaches (modern vs sa, both pruned), pruning (grounded pruned vs unpruned), or sa_pruning (SA pruned vs unpruned) (default: approaches)",
    )
    parser.add_argument(
        "--no-show",
        action="store_true",
        default=None,
        help="Save image without opening GUI window",
    )
    return parser.parse_args()


def resolve_csv_path(csv_path):
    if csv_path:
        return csv_path
    results_dir = os.path.join(SCRIPT_DIR, "results")
    for search_dir in [results_dir, SCRIPT_DIR]:
        candidates = sorted(glob.glob(os.path.join(search_dir, "benchmark_synthetic_*.csv")))
        if candidates:
            return candidates[-1]
        candidates = sorted(glob.glob(os.path.join(search_dir, "benchmark_realworld_*.csv")))
        if candidates:
            return candidates[-1]
    raise FileNotFoundError("No benchmark_*.csv found. Pass the path as an argument.")


def is_synthetic_csv(csv_path):
    """Check if a CSV is from a synthetic benchmark run."""
    with open(csv_path, newline="") as f:
        reader = csv.reader(f)
        header = next(reader, [])
    return "Layers" in header


def _float_or_none(val):
    """Convert a CSV value to float, returning None for N/A or missing."""
    if val is None or val == "N/A" or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _detect_realworld_configs(header):
    """Auto-detect config prefixes from realworld CSV header."""
    configs = set()
    for col in header:
        if col.endswith("_mean_wall_time_s"):
            prefix = col[: -len("_mean_wall_time_s")]
            configs.add(prefix)
    return sorted(configs)


def load_rows(csv_path):
    rows = []
    with open(csv_path, newline="") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        configs = _detect_realworld_configs(header)
        if not configs:
            # Fallback: try legacy avg_ columns
            configs = ["modern_prune", "modern_noprune", "sa_prune", "sa_noprune"]
        for row in reader:
            try:
                entry = {
                    "name": row["AF_Name"],
                    "attacks": int(row["Attack_Count"]),
                }
                for cfg in configs:
                    # Try new stat columns first, fall back to legacy avg_
                    mean_col = f"{cfg}_mean_wall_time_s"
                    std_col = f"{cfg}_std_wall_time_s"
                    legacy_col = f"{cfg}_avg_wall_time_s"
                    if mean_col in row:
                        entry[f"{cfg}_time"] = _float_or_none(row[mean_col])
                    elif legacy_col in row:
                        entry[f"{cfg}_time"] = _float_or_none(row[legacy_col])
                    else:
                        entry[f"{cfg}_time"] = None
                    entry[f"{cfg}_std"] = _float_or_none(row.get(std_col))
                    to_col = f"{cfg}_timeouts"
                    entry[f"{cfg}_timed_out"] = int(row.get(to_col, 0)) > 0
                entry["_configs"] = configs
                rows.append(entry)
            except (ValueError, KeyError):
                continue
    return rows


def _detect_synthetic_configs(header):
    """Auto-detect config prefixes from synthetic CSV header."""
    configs = set()
    _stat_prefixes = ("_mean_", "_median_", "_std_", "_min_", "_max_")
    for col in header:
        if col.endswith("_mean_wall_time_s"):
            prefix = col[: -len("_mean_wall_time_s")]
            configs.add(prefix)
        elif col.endswith("_wall_time_s") and not any(sp in col for sp in _stat_prefixes):
            prefix = col[: -len("_wall_time_s")]
            configs.add(prefix)
    return sorted(configs)


def load_synthetic_rows(csv_path):
    rows = []
    with open(csv_path, newline="") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        configs = _detect_synthetic_configs(header)
        if not configs:
            configs = ["modern_prune", "modern_noprune", "sa_prune", "sa_noprune"]
        for row in reader:
            try:
                entry = {
                    "layers": int(row["Layers"]),
                    "arg_count": int(row["Arg_Count"]),
                    "attack_count": int(row["Attack_Count"]),
                    "_configs": configs,
                }
                for cfg in configs:
                    mean_col = f"{cfg}_mean_wall_time_s"
                    std_col = f"{cfg}_std_wall_time_s"
                    legacy_col = f"{cfg}_wall_time_s"
                    if mean_col in row:
                        entry[f"{cfg}_time"] = _float_or_none(row[mean_col])
                    elif legacy_col in row:
                        entry[f"{cfg}_time"] = _float_or_none(row[legacy_col])
                    else:
                        entry[f"{cfg}_time"] = None
                    entry[f"{cfg}_std"] = _float_or_none(row.get(std_col))
                    to_val = row.get(f"{cfg}_timed_out", "False")
                    entry[f"{cfg}_timed_out"] = to_val in ("True", "1", "true")
                rows.append(entry)
            except (ValueError, KeyError):
                continue
    return rows


_CONFIG_STYLES = {
    "modern_prune":   ("Grounded (pruned)",   "#1f77b4", "o"),
    "modern_noprune": ("Grounded (unpruned)", "#aec7e8", "s"),
    "sa_prune":       ("SA (pruned)",         "#d62728", "^"),
    "sa_noprune":     ("SA (unpruned)",       "#ff9896", "D"),
}
_FALLBACK_COLORS  = ["#2ca02c", "#ff7f0e", "#9467bd", "#8c564b", "#e377c2"]
_FALLBACK_MARKERS = ["o", "s", "^", "D", "v", "P", "X"]


def _style_for(cfg, idx):
    """Return (label, color, marker) for a config key."""
    if cfg in _CONFIG_STYLES:
        return _CONFIG_STYLES[cfg]
    color = _FALLBACK_COLORS[idx % len(_FALLBACK_COLORS)]
    marker = _FALLBACK_MARKERS[idx % len(_FALLBACK_MARKERS)]
    return (cfg, color, marker)


def plot_synthetic(csv_path, args, plot_configs=None):
    rows = load_synthetic_rows(csv_path)
    if not rows:
        sys.exit("No valid rows found in synthetic CSV.")

    rows.sort(key=lambda r: r["layers"])
    detected_configs = rows[0].get("_configs", list(_CONFIG_STYLES.keys()))
    if plot_configs:
        detected_configs = [c for c in detected_configs if c in plot_configs]
    if not detected_configs:
        sys.exit("No matching configs found in CSV. Check plot_configs in config.json.")

    fig, ax = plt.subplots(figsize=(12, 6))
    layers = [r["layers"] for r in rows]

    if args.plot == "cactus":
        for ci, cfg_key in enumerate(detected_configs):
            label, color, marker = _style_for(cfg_key, ci)
            solved = sorted(
                r.get(f"{cfg_key}_time")
                for r in rows
                if r.get(f"{cfg_key}_time") is not None
                and not r.get(f"{cfg_key}_timed_out", False)
            )
            if solved:
                ax.plot(np.arange(1, len(solved) + 1), solved, color=color,
                        linewidth=2, marker=marker, markersize=5,
                        label=f"{label} ({len(solved)} solved)")

        ax.set_xlabel("Instances Solved", fontsize=12)
        ax.set_ylabel("Wall Time (s)", fontsize=12)
        ax.set_title("Synthetic Cycle-Ladder: Cactus Plot", fontsize=13)

    else:
        for ci, cfg_key in enumerate(detected_configs):
            label, color, marker = _style_for(cfg_key, ci)

            xs, times, stds = [], [], []
            for r in rows:
                t = r.get(f"{cfg_key}_time")
                if t is not None and not r.get(f"{cfg_key}_timed_out", False):
                    xs.append(r["layers"])
                    times.append(t)
                    stds.append(r.get(f"{cfg_key}_std") or 0.0)

            if args.plot == "errorbar":
                ax.errorbar(xs, times, yerr=stds, color=color, linewidth=2,
                            marker=marker, markersize=6, capsize=4, capthick=1.5,
                            label=label)
            else:
                ax.plot(xs, times, color=color, linewidth=2, marker=marker,
                        markersize=6, label=label)

            # Mark timeouts
            to_xs = [r["layers"] for r in rows if r.get(f"{cfg_key}_timed_out")]
            to_ts = [r[f"{cfg_key}_time"] for r in rows
                     if r.get(f"{cfg_key}_timed_out") and r.get(f"{cfg_key}_time") is not None]
            if to_xs and to_ts:
                ax.scatter(to_xs[:len(to_ts)], to_ts, s=60, color=color, marker="x",
                           linewidths=2, label=f"{label} T/O")

        ax.set_xlabel("Layers (cycle-ladder)", fontsize=12)
        ylabel = "Wall Time — mean ± std (s)" if args.plot == "errorbar" else "Wall Time (s)"
        ax.set_ylabel(ylabel, fontsize=12)
        title = "Synthetic Cycle-Ladder: Runtime vs Graph Size"
        if args.plot == "errorbar":
            title += " (mean ± std)"
        ax.set_title(title, fontsize=13)
        ax.set_xticks(layers)
    ax.set_yscale(args.scale)
    ax.grid(True, which="both", linestyle="--", alpha=0.35)
    ax.legend(loc="upper left", fontsize=9)

    plt.tight_layout()
    out_path = os.path.splitext(csv_path)[0] + f"_{args.plot}_{args.scale}.png"
    plt.savefig(out_path, dpi=150)
    print(f"Plot: {args.plot}")
    print(f"Scale: {args.scale}")
    print(f"Saved: {out_path}")
    if not args.no_show:
        plt.show()


def main():
    args = parse_args()
    cfg = load_config(args.config)

    # Resolve: CLI flag > config.json > hardcoded default
    def pick(cli_val, cfg_key, default):
        if cli_val is not None:
            return cli_val
        return cfg.get(cfg_key, default)

    args.scale   = pick(args.scale,   "plot_scale",   "log")
    args.plot    = pick(args.plot,    "plot_style",   "dots")
    args.compare = pick(args.compare, "plot_compare", "approaches")
    args.no_show = pick(args.no_show, "plot_no_show", False)
    plot_configs = cfg.get("plot_configs", None)  # e.g. ["modern_prune", "sa_prune"]
    csv_path_cfg = cfg.get("plot_csv", None)
    csv_input    = args.csv_path or csv_path_cfg

    try:
        csv_path = resolve_csv_path(csv_input)
    except FileNotFoundError as e:
        sys.exit(str(e))

    print(f"Reading: {csv_path}")

    if is_synthetic_csv(csv_path):
        print("Detected synthetic CSV → plotting configs vs layers")
        plot_synthetic(csv_path, args, plot_configs)
        return

    rows = load_rows(csv_path)
    if not rows:
        sys.exit("No valid rows found in CSV.")

    color_a = "#1f77b4"   # blue
    color_b = "#d62728"   # red
    fig, ax = plt.subplots(figsize=(12, 6))
    detected_configs = rows[0].get("_configs", ["modern_prune", "modern_noprune", "sa_prune", "sa_noprune"])

    if args.compare == "pruning":
        key_a,   key_b   = "modern_prune_time",       "modern_noprune_time"
        to_a,    to_b    = "modern_prune_timed_out",   "modern_noprune_timed_out"
        std_a,   std_b   = "modern_prune_std",         "modern_noprune_std"
        label_a, label_b = "modern pruned",            "modern unpruned"
        title_suffix      = "Grounded: Pruned vs Unpruned"
    elif args.compare == "sa_pruning":
        key_a,   key_b   = "sa_prune_time",            "sa_noprune_time"
        to_a,    to_b    = "sa_prune_timed_out",        "sa_noprune_timed_out"
        std_a,   std_b   = "sa_prune_std",              "sa_noprune_std"
        label_a, label_b = "SA pruned",                 "SA unpruned"
        title_suffix      = "SA: Pruned vs Unpruned"
    else:
        key_a,   key_b   = "modern_prune_time",       "sa_prune_time"
        to_a,    to_b    = "modern_prune_timed_out",   "sa_prune_timed_out"
        std_a,   std_b   = "modern_prune_std",         "sa_prune_std"
        label_a, label_b = "modern_prune",             "sa_prune"
        title_suffix      = "Pruned Approaches: modern vs sa"

    if args.plot == "cactus":
        solved_a = sorted(r[key_a] for r in rows if not r.get(to_a) and r.get(key_a) is not None)
        solved_b = sorted(r[key_b] for r in rows if not r.get(to_b) and r.get(key_b) is not None)

        ax.plot(np.arange(1, len(solved_a) + 1), solved_a,
               color=color_a, linewidth=2, label=f"{label_a} ({len(solved_a)} solved)")
        ax.plot(np.arange(1, len(solved_b) + 1), solved_b,
               color=color_b, linewidth=2, label=f"{label_b} ({len(solved_b)} solved)")

        ax.set_xlabel("Instances Solved", fontsize=12)
        ax.set_ylabel("Wall Time (s)", fontsize=12)
        ax.set_title(f"Cactus Plot: {title_suffix}", fontsize=13)

    elif args.plot == "errorbar":
        # Sort by series A time for direct comparison.
        rows.sort(key=lambda r: r.get(key_a) or float("inf"))

        x = np.arange(1, len(rows) + 1)
        vals_a = np.array([r.get(key_a, 0) or 0 for r in rows])
        vals_b = np.array([r.get(key_b, 0) or 0 for r in rows])
        errs_a = np.array([r.get(std_a, 0) or 0 for r in rows])
        errs_b = np.array([r.get(std_b, 0) or 0 for r in rows])
        mask_a = np.array([r.get(to_a, False) for r in rows])
        mask_b = np.array([r.get(to_b, False) for r in rows])

        ax.errorbar(x[~mask_a], vals_a[~mask_a], yerr=errs_a[~mask_a],
                    color=color_a, fmt="o", markersize=5, capsize=3, capthick=1.2,
                    linewidth=1.2, alpha=0.85, label=label_a)
        ax.errorbar(x[~mask_b], vals_b[~mask_b], yerr=errs_b[~mask_b],
                    color=color_b, fmt="o", markersize=5, capsize=3, capthick=1.2,
                    linewidth=1.2, alpha=0.85, label=label_b)
        if mask_a.any():
            ax.scatter(x[mask_a], vals_a[mask_a], s=42, color=color_a, marker="x",
                       linewidths=1.5, label=f"{label_a} timeout")
        if mask_b.any():
            ax.scatter(x[mask_b], vals_b[mask_b], s=42, color=color_b, marker="x",
                       linewidths=1.5, label=f"{label_b} timeout")

        ax.set_xlabel(f"AF Index (sorted by {label_a} mean wall time)", fontsize=12)
        ax.set_ylabel("Wall Time — mean ± std (s)", fontsize=12)
        ax.set_title(f"{title_suffix}: Mean ± Std Dev", fontsize=13)

    else:
        rows.sort(key=lambda r: r.get(key_a) or float("inf"))

        x = np.arange(1, len(rows) + 1)
        vals_a = np.array([r.get(key_a, 0) or 0 for r in rows])
        vals_b = np.array([r.get(key_b, 0) or 0 for r in rows])
        mask_a = np.array([r.get(to_a, False) for r in rows])
        mask_b = np.array([r.get(to_b, False) for r in rows])

        if args.plot == "dots":
            ms = 36
            ax.scatter(x[~mask_a], vals_a[~mask_a], s=ms, color=color_a, alpha=0.8, label=label_a)
            ax.scatter(x[~mask_b], vals_b[~mask_b], s=ms, color=color_b, alpha=0.8, label=label_b)
            if mask_a.any():
                ax.scatter(x[mask_a], vals_a[mask_a], s=ms, color=color_a, marker="x", linewidths=1.5,
                           label=f"{label_a} timeout")
            if mask_b.any():
                ax.scatter(x[mask_b], vals_b[mask_b], s=ms, color=color_b, marker="x", linewidths=1.5,
                           label=f"{label_b} timeout")
        else:  # lines
            ax.plot(x, vals_a, color=color_a, linewidth=1.8, marker="o", markersize=4, label=label_a)
            ax.plot(x, vals_b, color=color_b, linewidth=1.8, marker="o", markersize=4, label=label_b)
            if mask_a.any():
                ax.scatter(x[mask_a], vals_a[mask_a], s=42, color=color_a, marker="x", linewidths=1.5,
                           label=f"{label_a} timeout")
            if mask_b.any():
                ax.scatter(x[mask_b], vals_b[mask_b], s=42, color=color_b, marker="x", linewidths=1.5,
                           label=f"{label_b} timeout")

        ax.set_xlabel(f"AF Index (sorted by {label_a} mean wall time)", fontsize=12)
        ax.set_ylabel("Mean Wall Time (s)", fontsize=12)
        ax.set_title(f"{title_suffix}: Sorted by {label_a} Time", fontsize=13)

    ax.set_yscale(args.scale)
    ax.grid(True, which="both", linestyle="--", alpha=0.35)
    ax.legend(loc="upper left", fontsize=9)

    plt.tight_layout()
    out_path = os.path.splitext(csv_path)[0] + f"_{args.plot}_{args.scale}.png"
    plt.savefig(out_path, dpi=150)
    print(f"Plot: {args.plot}")
    print(f"Scale: {args.scale}")
    print(f"Saved: {out_path}")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
