import random

# --- BOSS PARAMETERS ---
n_gatekeepers = 10   # Bottleneck cost is locked at 10
n_chaos_nodes = 20  # Size of the chaotic defense web
density = 0.2       # 20% chance of attack between any two chaos nodes (High cycle rate)

with open("af.lp", "w") as f:
    f.write("% --- THE FINAL BOSS AF ---\n\n")
    
    # 1. THE TARGET
    f.write("arg(target). enf(target).\n\n")
    
    # 2. THE GATEKEEPERS
    f.write("% Gatekeepers (Direct Attackers)\n")
    for i in range(1, n_gatekeepers + 1):
        f.write(f"arg(g{i}).\n")
        f.write(f"att(g{i}, target).\n")
    f.write("\n")
    
    # 3. THE CHAOS ZONE
    f.write("% Chaos Nodes (The Random Web)\n")
    for i in range(1, n_chaos_nodes + 1):
        f.write(f"arg(c{i}).\n")
    f.write("\n")
    
    # 4. RANDOM ATTACKS FROM CHAOS TO GATEKEEPERS
    # Every gatekeeper is attacked by a random subset of the chaos web
    f.write("% Chaos attacking Gatekeepers\n")
    for g in range(1, n_gatekeepers + 1):
        for c in range(1, n_chaos_nodes + 1):
            if random.random() < density:
                f.write(f"att(c{c}, g{g}).\n")
    f.write("\n")
    
    # 5. RANDOM MUTUAL ATTACKS WITHIN THE CHAOS ZONE (The trap)
    f.write("% Internal Chaos Web (Unstructured NP-Hard zone)\n")
    edges = 0
    for i in range(1, n_chaos_nodes + 1):
        for j in range(1, n_chaos_nodes + 1):
            if i != j and random.random() < density:
                f.write(f"att(c{i}, c{j}).\n")
                edges += 1

print(f"Boss graph generated in af.lp!")
print(f"Target: 1 | Gatekeepers: {n_gatekeepers} | Chaos Nodes: {n_chaos_nodes}")
print(f"Internal Chaos Attacks: {edges}")