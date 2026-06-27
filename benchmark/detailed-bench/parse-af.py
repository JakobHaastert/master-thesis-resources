import argparse
import os
import sys


def parse_af(af_path, arg_path=None, output_path=None):
    """Parse an ICCMA .af file (and optional .af.arg) into clingo syntax.

    .af format:
        p af <num_args>
        # <arg_name>       (one per argument, order defines 1-indexed ID)
        <id1> <id2>        (attack: argument at position id1 attacks id2)

    .af.arg format:
        Single integer = 1-indexed position of the argument to enforce.

    Output clingo syntax:
        arg(<name>).
        att(<attacker>, <defender>).
        enf(<name>).   (if .af.arg provided)
    """
    args_list = [] 

    with open(af_path, "r") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if line.startswith("p af"):
                continue
            if line.startswith("#"):
                name = line[1:].strip()
                args_list.append(name)

    attacks = []
    with open(af_path, "r") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("p ") or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) == 2:
                try:
                    a_idx = int(parts[0])
                    b_idx = int(parts[1])
                    attacks.append((args_list[a_idx - 1], args_list[b_idx - 1]))
                except (ValueError, IndexError):
                    print(f"Warning: skipping malformed attack line: {line}", file=sys.stderr)

    enf_name = None
    if arg_path and os.path.exists(arg_path):
        with open(arg_path, "r") as f:
            content = f.read().strip()
            try:
                enf_idx = int(content)
                enf_name = args_list[enf_idx - 1]
            except (ValueError, IndexError):
                print(f"Warning: could not resolve enforced argument index '{content}'", file=sys.stderr)

    lines = []
    for name in args_list:
        if name == enf_name:
            lines.append(f"arg({name}). enf({name}).")
        else:
            lines.append(f"arg({name}).")

    for attacker, defender in attacks:
        lines.append(f"att({attacker}, {defender}).")

    result = "\n".join(lines) + "\n"

    if output_path:
        with open(output_path, "w") as f:
            f.write(result)
        print(f"Written {len(args_list)} arguments, {len(attacks)} attacks to {output_path}")
        if enf_name:
            print(f"Enforced argument: {enf_name}")
    else:
        sys.stdout.write(result)

    return args_list, attacks, enf_name


def main():
    parser = argparse.ArgumentParser(description="Parse ICCMA .af files into clingo AF syntax")
    parser.add_argument("af_file", help="Path to the .af file")
    parser.add_argument("-o", "--output", default=None,
                        help="Output .lp file (default: stdout)")
    parser.add_argument("--no-enf", action="store_true",
                        help="Skip reading the .af.arg file even if it exists")
    parser.add_argument("--batch", action="store_true",
                        help="Convert all .af files in the directory of af_file")

    args = parser.parse_args()

    if args.batch:
        af_dir = os.path.dirname(args.af_file) or "."
        af_files = sorted(f for f in os.listdir(af_dir) if f.endswith(".af"))
        out_dir = os.path.join(af_dir, "lp")
        os.makedirs(out_dir, exist_ok=True)

        for af_name in af_files:
            af_path = os.path.join(af_dir, af_name)
            arg_path = af_path + ".arg" if not args.no_enf else None
            out_path = os.path.join(out_dir, af_name.replace(".af", ".lp"))
            try:
                n_args, atts, enf = parse_af(af_path, arg_path, out_path)
            except Exception as e:
                print(f"Error processing {af_name}: {e}", file=sys.stderr)
        print(f"\nBatch done. Converted {len(af_files)} files to {out_dir}")
    else:
        af_path = args.af_file
        arg_path = af_path + ".arg" if not args.no_enf else None
        parse_af(af_path, arg_path, args.output)


if __name__ == "__main__":
    main()
