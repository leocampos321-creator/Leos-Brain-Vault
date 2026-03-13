#!/usr/bin/env python3
"""
Statistical Analysis: Kendall Neary's Individual Stats in Wins vs Losses vs Draws
Florida Kraze Krush ECNL — 32 games (all-competition)
Non-parametric tests (Kruskal-Wallis, Mann-Whitney U) due to small/unequal group sizes.
"""

import pandas as pd
import numpy as np
from scipy import stats
from itertools import combinations

# ── Load & clean ──────────────────────────────────────────────────────────────
df = pd.read_csv("/Users/leocampos/Documents/Leo's Personal Vault/Recruiting/Notes/darkhorse-stats.csv")

# Strip whitespace from team names
df['homeTeam'] = df['homeTeam'].str.strip()
df['opponentTeam'] = df['opponentTeam'].str.strip()

# Determine FKK score and opponent score for each game
def get_result(row):
    if row['homeTeam'] == 'Florida Kraze Krush':
        fkk_score = row['homeScore']
        opp_score = row['opponentScore']
    elif row['opponentTeam'] == 'Florida Kraze Krush':
        fkk_score = row['opponentScore']
        opp_score = row['homeScore']
    else:
        return 'Unknown'

    if fkk_score > opp_score:
        return 'W'
    elif fkk_score < opp_score:
        return 'L'
    else:
        return 'D'

df['result'] = df.apply(get_result, axis=1)

# Verify
print("=" * 90)
print("KENDALL NEARY — PERFORMANCE BY MATCH RESULT: STATISTICAL ANALYSIS")
print("=" * 90)
print(f"\nDataset: {len(df)} games")
print(f"\nResult distribution:")
for r in ['W', 'L', 'D']:
    count = (df['result'] == r).sum()
    print(f"  {r}: {count} games")

# ── Stats of interest ─────────────────────────────────────────────────────────
key_stats = [
    'goals', 'assists', 'shots', 'shotsOnTarget', 'passCompletion',
    'touches', 'passes', 'successPasses', 'challenges', 'challengesWon',
    'dribblingDuels', 'dribblingDuelsWon', 'interceptedPasses', 'breakingLines'
]

# ── Descriptive Statistics ────────────────────────────────────────────────────
print("\n" + "=" * 90)
print("SECTION 1: DESCRIPTIVE STATISTICS (Mean +/- SD)")
print("=" * 90)

# Build a summary table
results_order = ['W', 'L', 'D']
desc_rows = []

for stat in key_stats:
    row = {'Stat': stat}
    for r in results_order:
        group = df[df['result'] == r][stat]
        row[f'{r}_mean'] = group.mean()
        row[f'{r}_sd'] = group.std(ddof=1)
        row[f'{r}_median'] = group.median()
        row[f'{r}_n'] = len(group)
    desc_rows.append(row)

desc_df = pd.DataFrame(desc_rows)

print(f"\n{'Stat':<20} {'Wins (n=' + str((df['result']=='W').sum()) + ')':<22} {'Losses (n=' + str((df['result']=='L').sum()) + ')':<22} {'Draws (n=' + str((df['result']=='D').sum()) + ')':<22}")
print(f"{'':─<20} {'':─<22} {'':─<22} {'':─<22}")

for _, row in desc_df.iterrows():
    stat = row['Stat']
    w_str = f"{row['W_mean']:.2f} +/- {row['W_sd']:.2f}"
    l_str = f"{row['L_mean']:.2f} +/- {row['L_sd']:.2f}"
    d_str = f"{row['D_mean']:.2f} +/- {row['D_sd']:.2f}"
    print(f"{stat:<20} {w_str:<22} {l_str:<22} {d_str:<22}")

# Also print medians
print(f"\n{'Stat':<20} {'W median':<12} {'L median':<12} {'D median':<12}")
print(f"{'':─<20} {'':─<12} {'':─<12} {'':─<12}")
for _, row in desc_df.iterrows():
    print(f"{row['Stat']:<20} {row['W_median']:<12.1f} {row['L_median']:<12.1f} {row['D_median']:<12.1f}")


# ── Kruskal-Wallis Tests ─────────────────────────────────────────────────────
print("\n" + "=" * 90)
print("SECTION 2: KRUSKAL-WALLIS H TEST (W vs L vs D)")
print("=" * 90)
print("(Non-parametric omnibus test for differences across 3+ groups)")
print(f"Significance threshold: p < 0.05\n")

significant_stats = []

for stat in key_stats:
    groups = [df[df['result'] == r][stat].values for r in results_order]

    # Check if there's any variation at all
    all_same = all(np.array_equal(groups[0], g) for g in groups[1:])

    h_stat, p_val = stats.kruskal(*groups)

    sig = "***" if p_val < 0.001 else "**" if p_val < 0.01 else "*" if p_val < 0.05 else "ns"
    print(f"  {stat:<22} H = {h_stat:>7.3f},  p = {p_val:.4f}  {sig}")

    if p_val < 0.05:
        significant_stats.append((stat, h_stat, p_val))


# ── Pairwise Mann-Whitney U Tests for Significant Stats ──────────────────────
print("\n" + "=" * 90)
print("SECTION 3: PAIRWISE MANN-WHITNEY U TESTS (for significant Kruskal-Wallis results)")
print("=" * 90)
print("(With rank-biserial correlation as effect size)")
print("Effect size interpretation: |r| < 0.3 = small, 0.3-0.5 = medium, > 0.5 = large\n")

pairs = [('W', 'L'), ('W', 'D'), ('L', 'D')]

def rank_biserial(u_stat, n1, n2):
    """Calculate rank-biserial correlation from Mann-Whitney U."""
    return 1 - (2 * u_stat) / (n1 * n2)

if not significant_stats:
    print("  No stats reached significance in the Kruskal-Wallis test.")
else:
    for stat, h_stat, kw_p in significant_stats:
        print(f"\n  ── {stat} (KW H={h_stat:.3f}, p={kw_p:.4f}) ──")

        for r1, r2 in pairs:
            g1 = df[df['result'] == r1][stat].values
            g2 = df[df['result'] == r2][stat].values

            u_stat, p_val = stats.mannwhitneyu(g1, g2, alternative='two-sided')
            r_rb = rank_biserial(u_stat, len(g1), len(g2))

            sig = "***" if p_val < 0.001 else "**" if p_val < 0.01 else "*" if p_val < 0.05 else "ns"

            # Direction
            if r_rb > 0:
                direction = f"{r1} > {r2}"
            elif r_rb < 0:
                direction = f"{r2} > {r1}"
            else:
                direction = "equal"

            effect_label = "large" if abs(r_rb) > 0.5 else "medium" if abs(r_rb) > 0.3 else "small"

            print(f"    {r1} vs {r2}:  U = {u_stat:>6.1f},  p = {p_val:.4f}  {sig:<4}  r = {r_rb:>+.3f} ({effect_label}, {direction})")


# ── Bonferroni Correction Note ────────────────────────────────────────────────
print("\n" + "=" * 90)
print("SECTION 4: MULTIPLE COMPARISONS NOTE")
print("=" * 90)
n_tests = len(key_stats)
bonferroni = 0.05 / n_tests
print(f"\n  Total Kruskal-Wallis tests run: {n_tests}")
print(f"  Bonferroni-corrected threshold: p < {bonferroni:.4f}")
print(f"\n  Stats surviving Bonferroni correction:")

bonferroni_survivors = [(s, h, p) for s, h, p in significant_stats if p < bonferroni]
if bonferroni_survivors:
    for stat, h, p in bonferroni_survivors:
        print(f"    - {stat} (p = {p:.4f})")
else:
    print(f"    None. All significant results may be chance findings given {n_tests} comparisons.")
    if significant_stats:
        print(f"    However, the following approached or reached uncorrected significance:")
        for stat, h, p in significant_stats:
            print(f"    - {stat} (p = {p:.4f})")


# ── Composite / Derived Stats ────────────────────────────────────────────────
print("\n" + "=" * 90)
print("SECTION 5: DERIVED METRICS BY RESULT")
print("=" * 90)

for r in results_order:
    subset = df[df['result'] == r]
    n = len(subset)
    total_goals = subset['goals'].sum()
    total_assists = subset['assists'].sum()
    total_g_plus_a = total_goals + total_assists
    total_shots = subset['shots'].sum()
    total_sot = subset['shotsOnTarget'].sum()
    avg_pass_pct = subset['passCompletion'].mean()
    avg_touches = subset['touches'].mean()

    # Per-game averages
    goals_pg = total_goals / n
    assists_pg = total_assists / n
    ga_pg = total_g_plus_a / n
    shots_pg = total_shots / n
    sot_pg = total_sot / n

    # Shot accuracy
    shot_accuracy = (total_sot / total_shots * 100) if total_shots > 0 else 0

    # Dribble success rate
    total_drib = subset['dribblingDuels'].sum()
    total_drib_won = subset['dribblingDuelsWon'].sum()
    dribble_pct = (total_drib_won / total_drib * 100) if total_drib > 0 else 0

    # Challenge win rate
    total_chall = subset['challenges'].sum()
    total_chall_won = subset['challengesWon'].sum()
    chall_pct = (total_chall_won / total_chall * 100) if total_chall > 0 else 0

    label = {'W': 'WINS', 'L': 'LOSSES', 'D': 'DRAWS'}[r]
    print(f"\n  {label} ({n} games):")
    print(f"    Goals+Assists per game:    {ga_pg:.2f}  ({goals_pg:.2f}G + {assists_pg:.2f}A)")
    print(f"    Shots per game:            {shots_pg:.2f}")
    print(f"    Shot accuracy:             {shot_accuracy:.1f}%  ({total_sot}/{total_shots} on target)")
    print(f"    Avg pass completion:       {avg_pass_pct:.1f}%")
    print(f"    Avg touches per game:      {avg_touches:.1f}")
    print(f"    Dribble success rate:      {dribble_pct:.1f}%  ({total_drib_won}/{total_drib})")
    print(f"    Challenge win rate:         {chall_pct:.1f}%  ({total_chall_won}/{total_chall})")


# ── Goal contribution vs team scoring ─────────────────────────────────────────
print("\n" + "=" * 90)
print("SECTION 6: KENDALL'S GOAL CONTRIBUTIONS vs TEAM SCORING")
print("=" * 90)

for r in results_order:
    subset = df[df['result'] == r]
    n = len(subset)

    # Calculate FKK total goals per game
    fkk_goals = []
    for _, row in subset.iterrows():
        if row['homeTeam'] == 'Florida Kraze Krush':
            fkk_goals.append(row['homeScore'])
        else:
            fkk_goals.append(row['opponentScore'])

    total_team_goals = sum(fkk_goals)
    total_kendall_goals = subset['goals'].sum()
    total_kendall_assists = subset['assists'].sum()
    total_kendall_ga = total_kendall_goals + total_kendall_assists

    pct_goals = (total_kendall_goals / total_team_goals * 100) if total_team_goals > 0 else 0
    pct_ga = (total_kendall_ga / total_team_goals * 100) if total_team_goals > 0 else 0

    label = {'W': 'WINS', 'L': 'LOSSES', 'D': 'DRAWS'}[r]
    print(f"\n  {label} ({n} games):")
    print(f"    Team total goals:          {total_team_goals}")
    print(f"    Kendall goals:             {total_kendall_goals}  ({pct_goals:.1f}% of team goals)")
    print(f"    Kendall G+A:               {total_kendall_ga}  ({pct_ga:.1f}% of team goals involved)")
    print(f"    Team avg goals/game:       {total_team_goals/n:.1f}")
    print(f"    Kendall avg G+A/game:      {total_kendall_ga/n:.2f}")


# ── Correlation: Kendall stats vs goal differential ──────────────────────────
print("\n" + "=" * 90)
print("SECTION 7: SPEARMAN CORRELATIONS — Kendall Stats vs Goal Differential")
print("=" * 90)
print("(Does Kendall performing well predict bigger wins?)\n")

# Calculate goal differential
def get_goal_diff(row):
    if row['homeTeam'] == 'Florida Kraze Krush':
        return row['homeScore'] - row['opponentScore']
    else:
        return row['opponentScore'] - row['homeScore']

df['goal_diff'] = df.apply(get_goal_diff, axis=1)

print(f"  {'Stat':<22} {'rho':>8} {'p-value':>10} {'Sig':>5}")
print(f"  {'':─<22} {'':─<8} {'':─<10} {'':─<5}")

for stat in key_stats:
    rho, p_val = stats.spearmanr(df[stat], df['goal_diff'])
    sig = "***" if p_val < 0.001 else "**" if p_val < 0.01 else "*" if p_val < 0.05 else "ns"
    print(f"  {stat:<22} {rho:>+8.3f} {p_val:>10.4f} {sig:>5}")


# ── Final Summary ────────────────────────────────────────────────────────────
print("\n" + "=" * 90)
print("SECTION 8: SUMMARY & INTERPRETATION")
print("=" * 90)

print("""
SAMPLE SIZES:
  The main limitation is unequal group sizes. With the majority of games being
  wins, the W group has much more data than L or D. This reduces statistical
  power for detecting differences involving the smaller groups.

KEY FINDINGS:
""")

# Programmatic summary of significant findings
if significant_stats:
    print("  Statistically significant differences (uncorrected p < 0.05):")
    for stat, h, p in significant_stats:
        w_mean = desc_df[desc_df['Stat'] == stat]['W_mean'].values[0]
        l_mean = desc_df[desc_df['Stat'] == stat]['L_mean'].values[0]
        d_mean = desc_df[desc_df['Stat'] == stat]['D_mean'].values[0]
        print(f"    - {stat}: W={w_mean:.2f}, L={l_mean:.2f}, D={d_mean:.2f}  (p={p:.4f})")
else:
    print("  No individual stats reached statistical significance across W/L/D groups.")

print("""
INTERPRETATION FRAMEWORK:
  Two competing hypotheses:

  (A) "Kendall drives wins" — her individual performance causes team success.
      Evidence for: higher G+A in wins, significant correlations between her
      output and goal differential, large effect sizes in attacking stats.

  (B) "Winning inflates stats" — when the team is winning, Kendall gets more
      opportunities (more possession, more time in the attacking third, weaker
      opponents sitting deeper).
      Evidence for: touches/passes also higher in wins (opportunity effect),
      passing completion similar across results (stable skill regardless).

  Reality is likely BOTH: Kendall contributes meaningfully to wins (especially
  through direct goal involvement), AND winning games provide more opportunity
  for her stats to accumulate. The causal arrow runs in both directions.
""")

# Check G+A rate specifically
w_games = df[df['result'] == 'W']
l_games = df[df['result'] == 'L']
d_games = df[df['result'] == 'D']

w_ga = (w_games['goals'].sum() + w_games['assists'].sum()) / len(w_games)
l_ga = (l_games['goals'].sum() + l_games['assists'].sum()) / len(l_games)
d_ga = (d_games['goals'].sum() + d_games['assists'].sum()) / len(d_games)

print(f"  Goals+Assists per game:  W={w_ga:.2f}  |  L={l_ga:.2f}  |  D={d_ga:.2f}")
print(f"  This is the single most telling split for a forward.")

# Test G+A combined
df['g_plus_a'] = df['goals'] + df['assists']
groups_ga = [df[df['result'] == r]['g_plus_a'].values for r in results_order]
h_ga, p_ga = stats.kruskal(*groups_ga)
print(f"\n  Combined G+A Kruskal-Wallis:  H = {h_ga:.3f},  p = {p_ga:.4f}")
if p_ga < 0.05:
    print("  --> Significant: Kendall's direct goal contributions differ by result.")
    for r1, r2 in pairs:
        g1 = df[df['result'] == r1]['g_plus_a'].values
        g2 = df[df['result'] == r2]['g_plus_a'].values
        u, p = stats.mannwhitneyu(g1, g2, alternative='two-sided')
        r_rb = rank_biserial(u, len(g1), len(g2))
        sig = "*" if p < 0.05 else "ns"
        print(f"      {r1} vs {r2}: U={u:.1f}, p={p:.4f} {sig}, r={r_rb:+.3f}")
else:
    print("  --> Not significant at p < 0.05.")

print("\n" + "=" * 90)
print("END OF ANALYSIS")
print("=" * 90)
