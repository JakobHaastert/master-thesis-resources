import clingo
import os

LOGIC_MAP = {
    "modern":   ("grounded-approach", "grounded-modern.lp"),
    "jakob":    ("grounded-approach", "grounded-jakob.lp"),
    "sa":       ("strongly-admissible-approach", "strongly-admissible.lp"),
    "apx-sa":   ("strongly-admissible-approach", "aspartix-strongly-admissible.lp")
}
SHARED = ["enf.lp", "af.lp"]

def get_optimal_results(key, prune):
    folder, logic_file = LOGIC_MAP[key]
    logic_path = os.path.join(folder, logic_file)
    
    # "0" finds all models, "--opt-mode=optN" ensures it collects ALL optimal models
    ctl = clingo.Control(["0", "--opt-mode=optN"])
    
    ctl.load(logic_path)
    min_path = os.path.join(folder, "minimize.lp")
    if os.path.exists(min_path): ctl.load(min_path)
    
    for s in SHARED:
        if os.path.exists(s): ctl.load(s)

    if prune and os.path.exists("prune.lp"):
        ctl.load("prune.lp")
    elif os.path.exists("unpruned.lp"):
        ctl.load("unpruned.lp")
    
    ctl.ground([("base", [])])
    
    opt_val = None
    optimal_models = set()
    
    with ctl.solve(yield_=True) as h:
        for m in h:
            current_cost = m.cost[0] if m.cost else 0
            
            # Reset the stored models if a strictly better cost is found
            if opt_val is None or current_cost < opt_val:
                opt_val = current_cost
                optimal_models.clear()
                
            # Capture the string representations of the shown atoms
            atoms = frozenset(str(s) for s in m.symbols(shown=True))
            optimal_models.add(atoms)
            
    if opt_val is None:
        opt_val = "UNSAT"
            
    return opt_val, optimal_models

def main():
    print("Verifying Pruned vs Unpruned equivalence...\n")
    print(f"{'Approach':<10} | {'Status':<6} | {'Opt Value':<9} | {'Models Found'}")
    print("-" * 55)
    
    all_passed = True
    
    for key in LOGIC_MAP:
        if not os.path.exists(os.path.join(LOGIC_MAP[key][0], LOGIC_MAP[key][1])):
            print(f"{key:<10} | SKIP   | Logic file not found")
            continue

        try:
            opt_u, models_u = get_optimal_results(key, False)
            opt_p, models_p = get_optimal_results(key, True)
            
            if opt_u == opt_p and models_u == models_p:
                status = "PASS"
            else:
                status = "FAIL"
                all_passed = False
                
            print(f"{key:<10} | {status:<6} | {str(opt_u):<9} | {len(models_u)} unpruned, {len(models_p)} pruned")
            
            if status == "FAIL":
                print(f"\n  [!] Mismatch detected for {key}:\n      Unpruned Opt: {opt_u}, Pruned Opt: {opt_p}")
        except Exception as e:
            print(f"{key:<10} | ERROR  | {str(e)}")
            all_passed = False
            
    print("\n" + ("SUCCESS: All pruned approaches match their unpruned counterparts perfectly!" if all_passed else "WARNING: Some mismatches were found. Check your logic!"))

if __name__ == "__main__":
    main()