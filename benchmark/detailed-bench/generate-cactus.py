import pandas as pd

df = pd.read_csv('results/benchmark_realworld_20260514_170530_first200.csv')

columns_to_plot = [
    ('modern_prune_median_wall_time_s', 'modern_prune_timeouts'),
    ('modern_noprune_median_wall_time_s', 'modern_noprune_timeouts'),
    ('sa_prune_median_wall_time_s', 'sa_prune_timeouts'),
    ('sa_noprune_median_wall_time_s', 'sa_noprune_timeouts')
]

for time_col, timeout_col in columns_to_plot:
    strictly_solved_df = df[df[timeout_col] == 0]
    
    data = pd.to_numeric(strictly_solved_df[time_col], errors='coerce').dropna()
    
    sorted_data = data.sort_values().values
    
    coords = ""
    for x, y in enumerate(sorted_data):
        coords += f"({x}, {y:.3f}) "
        
    print(f"--- Data for {time_col} (Strictly Solved: {len(sorted_data)} AFs) ---")
    print(coords)
    print("\n")