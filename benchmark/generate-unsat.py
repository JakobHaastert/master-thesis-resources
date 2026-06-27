import random

n_args = 150
density = 0.15

with open("af.lp", "w") as f:
    f.write("% --- STRICTLY ISOLATED UNSAT GRAPH ---\n\n")
    f.write("arg(target). enf(target).\n")
    
    for i in range(1, n_args + 1):
        f.write(f"arg(a{i}).\n")
    
    f.write("\n% The Anchor Cycle (Guarantees target is not Grounded)\n")
    f.write("att(a1, a2). att(a2, a1).\n")
    f.write("att(a1, target).\n\n")
    
    f.write("% The Random Web\n")
    for i in range(3, n_args + 1):
        for j in range(3, n_args + 1):
            if i != j and random.random() < density:
                f.write(f"att(a{i}, a{j}).\n")

print(f"Generated af.lp: {n_args} arguments. Target mathematically blocked.")