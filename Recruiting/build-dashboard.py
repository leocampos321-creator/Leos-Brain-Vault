#!/usr/bin/env python3
"""
Recruiting Dashboard Builder
Watches college notes in the vault and regenerates dashboard.html automatically.

Usage:
  python3 build-dashboard.py          # Build once
  python3 build-dashboard.py --watch  # Build + watch for changes
"""

import os
import sys
import json
import re
import time
import hashlib
import csv

VAULT = os.path.dirname(os.path.abspath(__file__))
COLLEGES_DIR = os.path.join(VAULT, "Colleges")
CAMP_TRACKER = os.path.join(VAULT, "Camp Invite Tracker.md")
STATS_CSV = os.path.join(VAULT, "Notes", "darkhorse-stats.csv")
OUTPUT_FILE = os.path.join(VAULT, "dashboard.html")

# Conference → Division mapping
CONF_TO_DIV = {
    "SEC": "D1", "ACC": "D1", "Big Ten": "D1", "Big 12": "D1",
    "Big East": "D1", "AAC": "D1", "ASUN": "D1", "WCC": "D1",
    "Mountain West": "D1", "Ivy League": "D1", "C-USA": "D1",
    "SoCon": "D1", "Summit League": "D1",
    "Sunshine State": "D2", "Sunshine State Conference": "D2",
    "Peach Belt": "D2", "GLIAC": "D2", "RMAC": "D2", "CCAA": "D2",
    "PacWest": "D2", "G-MAC": "D2", "SAC": "D2", "NE-10": "D2",
    "PSAC": "D2", "NSIC": "D2", "GLVC": "D2", "MIAA": "D2",
    "GNAC": "D2", "Gulf South": "D2", "CACC": "D2", "Lone Star": "D2",
    "Conference Carolinas": "D2",
    "UAA": "D3",
    "Sun Conference": "NAIA", "NAIA Independent": "NAIA",
    "FCSAA / NJCAA Region 8": "NJCAA",
}


def parse_yaml_frontmatter(filepath):
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()
    if not content.startswith("---"):
        return None, content
    end = content.find("---", 3)
    if end == -1:
        return None, content
    frontmatter = content[3:end].strip()
    data = {}
    for line in frontmatter.split("\n"):
        match = re.match(r'^(\w+):\s*"?([^"]*)"?\s*$', line)
        if match:
            data[match.group(1).strip()] = match.group(2).strip()
    return data, content


def parse_contact_history(content):
    """Extract contact history entries from the markdown content."""
    entries = []
    in_table = False
    header_found = False

    for line in content.split("\n"):
        if "Contact History" in line:
            in_table = True
            header_found = False
            continue
        if in_table:
            if line.strip().startswith("|") and "Date" in line and "Type" in line:
                header_found = True
                continue
            if header_found and line.strip().startswith("|---"):
                continue
            if header_found and line.strip().startswith("|"):
                parts = [p.strip() for p in line.split("|")[1:-1]]
                if len(parts) >= 3 and parts[0] and parts[0] != "":
                    entries.append({
                        "date": parts[0],
                        "type": parts[1],
                        "notes": parts[2] if len(parts) > 2 else ""
                    })
            elif header_found and not line.strip().startswith("|"):
                break
    return entries


def classify_response(entries):
    """Classify the type of response from contact history."""
    for entry in reversed(entries):
        t = entry["type"].lower()
        n = entry["notes"].lower()
        if "reply" in t or "response" in t or "coach response" in t:
            if "auto" in n or ("database" in n and "ncaa" in n):
                return "auto"
            if "camp" in n or "id camp" in n or "register" in n or "registration" in n:
                if "cell" in n or "phone" in n or "personal" in n or "look forward" in n:
                    return "personal + camp"
                return "camp invite"
            return "personal"
    return None


def parse_camp_invites():
    """Parse camp invite tracker and return set of school names with invites."""
    camp_schools = {}
    if not os.path.isfile(CAMP_TRACKER):
        return camp_schools
    with open(CAMP_TRACKER, "r", encoding="utf-8") as f:
        content = f.read()
    for line in content.split("\n"):
        if line.strip().startswith("|") and not line.strip().startswith("| School") and not line.strip().startswith("|---"):
            parts = [p.strip() for p in line.split("|")[1:-1]]
            if len(parts) >= 8:
                school = parts[0]
                status = parts[7] if len(parts) > 7 else ""
                if school and school != "School":
                    if school not in camp_schools:
                        camp_schools[school] = []
                    camp_schools[school].append({
                        "type": parts[1],
                        "dates": parts[2],
                        "status": status
                    })
    return camp_schools


def match_camp_school(school_name, camp_schools):
    """Fuzzy match school names to camp invite tracker entries."""
    if school_name in camp_schools:
        return camp_schools[school_name]
    name_lower = school_name.lower()
    for camp_name, invites in camp_schools.items():
        camp_lower = camp_name.lower()
        if camp_lower in name_lower or name_lower in camp_lower:
            return invites
        if name_lower.split()[0] == camp_lower.split()[0] and len(name_lower.split()[0]) > 3:
            return invites
    abbreviations = {
        "South Florida": "USF", "Florida Gulf Coast": "FGCU",
        "Virginia Tech": "Virginia Tech", "Oklahoma State": "Oklahoma State",
    }
    if school_name in abbreviations:
        abbr = abbreviations[school_name]
        if abbr in camp_schools:
            return camp_schools[abbr]
    return None


# ECNL Southeast opponent names as they appear in the DarkHorse CSV
# Includes current 2025-26 members + 2024-25 members whose games are in the data
ECNL_SE_OPPONENTS = {
    "FC Prime",
    "Sporting Jax",
    "GSA",                          # Gwinnett Soccer Academy
    "CESA",                         # Carolina Elite Soccer Academy
    "UFA",                          # United Futbol Academy
    "Atlanta Fire United",
    "Alabama FC",
    "Tampa Bay United",
    "Florida Premier FC",
    "Jacksonville FC",
    "Concorde Platinum",            # Concorde Fire SC (team name variant)
    "Concorde Fire Premier",        # Concorde Fire SC (team name variant)
    "Orlando City- Seminole",       # Orlando City YS
    "South Carolina United FC",     # ECNL SE in 2024-25
    "Florida Elite Soccer Academy", # ECNL SE in 2024-25
}


def load_player_stats():
    """Parse DarkHorse AI CSV and compute season stats."""
    games = []
    if not os.path.isfile(STATS_CSV):
        return None

    with open(STATS_CSV, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            home = row["homeTeam"].strip()
            opponent = row["opponentTeam"].strip()
            home_score = int(row["homeScore"])
            opp_score = int(row["opponentScore"])

            # Determine if FKK is home or away
            is_home = "Kraze" in home or "Florida Kraze" in home
            if is_home:
                fkk_score = home_score
                opp_name = opponent
                other_score = opp_score
            else:
                fkk_score = opp_score
                opp_name = home
                other_score = home_score

            if fkk_score > other_score:
                result = "W"
            elif fkk_score < other_score:
                result = "L"
            else:
                result = "D"

            int_fields = [
                "goals", "assists", "shots", "challenges", "shotsOnTarget",
                "goalConversion", "passCompletion", "successfulAction",
                "touches", "passes", "successPasses", "forwardPasses",
                "challengesWon", "dribblingDuels", "dribblingDuelsWon",
                "crosses", "successfulCrosses", "interceptedPasses",
                "breakingLines", "aerialChallenges", "successfulAerialDuels",
            ]

            game = {
                "opponent": opp_name,
                "home": is_home,
                "fkkScore": fkk_score,
                "oppScore": other_score,
                "result": result,
                "ecnl": opp_name in ECNL_SE_OPPONENTS,
            }
            for field in int_fields:
                game[field] = int(row.get(field, 0) or 0)
            games.append(game)

    # Compute totals and averages
    n = len(games)
    if n == 0:
        return None

    sum_fields = [
        "goals", "assists", "shots", "shotsOnTarget", "touches", "passes",
        "successPasses", "forwardPasses", "challenges", "challengesWon",
        "dribblingDuels", "dribblingDuelsWon", "crosses", "successfulCrosses",
        "interceptedPasses", "breakingLines",
    ]
    totals = {}
    for field in sum_fields:
        totals[field] = sum(g[field] for g in games)

    # Averages for percentage fields (passCompletion, successfulAction, goalConversion)
    avg_pass_completion = round(sum(g["passCompletion"] for g in games) / n, 1)
    avg_successful_action = round(sum(g["successfulAction"] for g in games) / n, 1)

    wins = sum(1 for g in games if g["result"] == "W")
    losses = sum(1 for g in games if g["result"] == "L")
    draws = sum(1 for g in games if g["result"] == "D")

    return {
        "games": games,
        "totals": totals,
        "avgPassCompletion": avg_pass_completion,
        "avgSuccessfulAction": avg_successful_action,
        "record": {"wins": wins, "losses": losses, "draws": draws},
        "gamesPlayed": n,
    }


def load_schools():
    schools = []
    camp_schools = parse_camp_invites()
    if not os.path.isdir(COLLEGES_DIR):
        return schools, []

    all_events = []

    for filename in sorted(os.listdir(COLLEGES_DIR)):
        if not filename.endswith(".md"):
            continue
        filepath = os.path.join(COLLEGES_DIR, filename)
        data, content = parse_yaml_frontmatter(filepath)
        if not data:
            continue

        name = data.get("name", filename.replace(".md", ""))
        conference = data.get("conference", "")
        contact_history = parse_contact_history(content)
        last_contact = ""
        if contact_history:
            dates = [e["date"] for e in contact_history if e["date"]]
            if dates:
                last_contact = dates[-1]

        response_type = classify_response(contact_history)
        division = CONF_TO_DIV.get(conference, "—")
        camp_invites = match_camp_school(name, camp_schools)
        has_camp = camp_invites is not None and len(camp_invites) > 0
        camp_count = len(camp_invites) if camp_invites else 0

        for entry in contact_history:
            all_events.append({
                "date": entry["date"],
                "school": name,
                "type": entry["type"],
                "notes": entry["notes"],
                "conference": conference,
                "division": division,
            })

        schools.append({
            "name": name,
            "conference": conference,
            "state": data.get("state", ""),
            "tier": data.get("tier", ""),
            "coach": data.get("coach", ""),
            "email": data.get("email", ""),
            "interest": data.get("interest", "unknown"),
            "status": data.get("status", "not_contacted"),
            "division": division,
            "lastContact": last_contact,
            "responseType": response_type or "",
            "hasCamp": has_camp,
            "campCount": camp_count,
        })

    all_events.sort(key=lambda e: e["date"] if e["date"] else "", reverse=True)
    return schools, all_events


def generate_html(schools, events, player_stats=None):
    schools_json = json.dumps(schools, indent=2)
    events_json = json.dumps(events[:200], indent=2)
    player_stats_json = json.dumps(player_stats, indent=2) if player_stats else "null"
    now = time.strftime("%B %d, %Y at %I:%M %p")

    total = len(schools)
    emailed = sum(1 for s in schools if s["status"] == "emailed")
    responded = sum(1 for s in schools if s["status"] == "responded")
    not_contacted = sum(1 for s in schools if s["status"] == "not_contacted")

    # Response rates by tier
    tier_stats = {}
    for s in schools:
        t = s["tier"] or "?"
        if t not in tier_stats:
            tier_stats[t] = {"total": 0, "responded": 0}
        tier_stats[t]["total"] += 1
        if s["status"] == "responded":
            tier_stats[t]["responded"] += 1

    # Response rates by division
    div_stats = {}
    for s in schools:
        d = s["division"]
        if d not in div_stats:
            div_stats[d] = {"total": 0, "responded": 0}
        div_stats[d]["total"] += 1
        if s["status"] == "responded":
            div_stats[d]["responded"] += 1

    tier_stats_json = json.dumps(tier_stats)
    div_stats_json = json.dumps(div_stats)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Kendall Neary | Recruiting Dashboard</title>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    background: #0f1117;
    color: #e1e4e8;
    padding: 24px;
    max-width: 1400px;
    margin: 0 auto;
  }}
  .header {{
    text-align: center;
    margin-bottom: 32px;
    padding-bottom: 24px;
    border-bottom: 1px solid #2d333b;
  }}
  .header h1 {{ font-size: 28px; font-weight: 700; color: #fff; margin-bottom: 4px; }}
  .header p {{ color: #8b949e; font-size: 14px; }}
  .header .updated {{ color: #484f58; font-size: 12px; margin-top: 4px; }}

  /* Tabs */
  .tabs {{
    display: flex;
    gap: 4px;
    margin-bottom: 24px;
    border-bottom: 1px solid #2d333b;
    padding-bottom: 0;
  }}
  .tab {{
    padding: 10px 20px;
    background: transparent;
    border: none;
    color: #8b949e;
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
    border-bottom: 2px solid transparent;
    margin-bottom: -1px;
    transition: all 0.2s;
  }}
  .tab:hover {{ color: #e1e4e8; }}
  .tab.active {{ color: #58a6ff; border-bottom-color: #58a6ff; }}
  .tab-content {{ display: none; }}
  .tab-content.active {{ display: block; }}

  /* Stats */
  .stats-row {{
    display: flex;
    gap: 16px;
    margin-bottom: 28px;
    flex-wrap: wrap;
  }}
  .stat-card {{
    flex: 1;
    min-width: 120px;
    background: #161b22;
    border: 1px solid #2d333b;
    border-radius: 12px;
    padding: 18px;
    text-align: center;
    cursor: pointer;
    transition: all 0.2s;
  }}
  .stat-card:hover, .stat-card.active {{
    border-color: #58a6ff;
    background: #1c2333;
  }}
  .stat-card .number {{
    font-size: 32px;
    font-weight: 700;
    line-height: 1;
    margin-bottom: 4px;
  }}
  .stat-card .label {{
    font-size: 12px;
    color: #8b949e;
    text-transform: uppercase;
    letter-spacing: 0.5px;
  }}
  .stat-total .number {{ color: #fff; }}
  .stat-emailed .number {{ color: #58a6ff; }}
  .stat-responded .number {{ color: #3fb950; }}
  .stat-not-contacted .number {{ color: #f0883e; }}

  /* Controls */
  .controls {{
    display: flex;
    gap: 12px;
    margin-bottom: 20px;
    flex-wrap: wrap;
    align-items: center;
  }}
  .search-box {{
    flex: 1;
    min-width: 200px;
    padding: 10px 14px;
    background: #161b22;
    border: 1px solid #2d333b;
    border-radius: 8px;
    color: #e1e4e8;
    font-size: 14px;
    outline: none;
  }}
  .search-box:focus {{ border-color: #58a6ff; }}
  .search-box::placeholder {{ color: #484f58; }}
  select.filter-select {{
    padding: 10px 14px;
    background: #161b22;
    border: 1px solid #2d333b;
    border-radius: 8px;
    color: #e1e4e8;
    font-size: 14px;
    outline: none;
    cursor: pointer;
    min-width: 140px;
  }}
  select.filter-select:focus {{ border-color: #58a6ff; }}

  /* Table */
  .table-container {{
    overflow-x: auto;
    border: 1px solid #2d333b;
    border-radius: 12px;
    background: #161b22;
  }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  thead th {{
    background: #1c2128;
    padding: 10px 12px;
    text-align: left;
    font-weight: 600;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: #8b949e;
    border-bottom: 1px solid #2d333b;
    cursor: pointer;
    user-select: none;
    white-space: nowrap;
  }}
  thead th:hover {{ color: #e1e4e8; }}
  thead th .sort-arrow {{ margin-left: 4px; opacity: 0.3; font-size: 10px; }}
  thead th.sorted .sort-arrow {{ opacity: 1; color: #58a6ff; }}
  tbody tr {{
    border-bottom: 1px solid #21262d;
    transition: background 0.15s;
  }}
  tbody tr:hover {{ background: #1c2128; }}
  tbody tr:last-child {{ border-bottom: none; }}
  td {{ padding: 9px 12px; white-space: nowrap; }}
  td.school-name {{ font-weight: 600; color: #fff; }}

  /* Badges */
  .badge {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 20px;
    font-size: 11px;
    font-weight: 600;
  }}
  .badge-emailed {{ background: rgba(88,166,255,0.15); color: #58a6ff; }}
  .badge-responded {{ background: rgba(63,185,80,0.15); color: #3fb950; }}
  .badge-not_contacted {{ background: rgba(240,136,62,0.15); color: #f0883e; }}

  .resp-badge {{
    display: inline-block;
    padding: 2px 7px;
    border-radius: 4px;
    font-size: 10px;
    font-weight: 600;
    margin-left: 4px;
  }}
  .resp-personal {{ background: rgba(63,185,80,0.2); color: #3fb950; }}
  .resp-auto {{ background: rgba(139,148,158,0.2); color: #8b949e; }}
  .resp-camp {{ background: rgba(210,153,34,0.2); color: #e3b341; }}
  .resp-personal-camp {{ background: rgba(163,113,247,0.2); color: #a371f7; }}

  .camp-badge {{
    display: inline-flex;
    align-items: center;
    gap: 3px;
    padding: 2px 7px;
    border-radius: 4px;
    font-size: 10px;
    font-weight: 600;
    background: rgba(210,153,34,0.15);
    color: #e3b341;
  }}

  .div-badge {{
    display: inline-block;
    padding: 2px 7px;
    border-radius: 4px;
    font-size: 10px;
    font-weight: 700;
  }}
  .div-D1 {{ background: rgba(88,166,255,0.15); color: #58a6ff; }}
  .div-D2 {{ background: rgba(163,113,247,0.15); color: #a371f7; }}
  .div-D3 {{ background: rgba(63,185,80,0.15); color: #3fb950; }}
  .div-NAIA {{ background: rgba(240,136,62,0.15); color: #f0883e; }}
  .div-NJCAA {{ background: rgba(139,148,158,0.15); color: #8b949e; }}

  .interest-high {{ color: #f778ba; font-weight: 600; }}
  .interest-unknown {{ color: #484f58; }}

  .tier-badge {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 24px;
    border-radius: 6px;
    font-size: 11px;
    font-weight: 700;
  }}
  .tier-1 {{ background: rgba(210,153,34,0.2); color: #e3b341; }}
  .tier-2 {{ background: rgba(163,113,247,0.15); color: #a371f7; }}
  .tier-3 {{ background: rgba(88,166,255,0.15); color: #58a6ff; }}
  .tier-4 {{ background: rgba(139,148,158,0.15); color: #8b949e; }}
  .tier-5 {{ background: rgba(72,79,88,0.15); color: #636c76; }}

  .email-link {{ color: #58a6ff; text-decoration: none; }}
  .email-link:hover {{ text-decoration: underline; }}
  .date-cell {{ color: #8b949e; font-size: 12px; }}
  .date-old {{ color: #f0883e; }}
  .empty-state {{ text-align: center; padding: 48px 16px; color: #484f58; }}

  /* Timeline */
  .timeline {{
    max-width: 900px;
    margin: 0 auto;
  }}
  .timeline-date-group {{
    margin-bottom: 24px;
  }}
  .timeline-date {{
    font-size: 14px;
    font-weight: 700;
    color: #58a6ff;
    margin-bottom: 10px;
    padding-bottom: 6px;
    border-bottom: 1px solid #2d333b;
  }}
  .timeline-event {{
    display: flex;
    gap: 12px;
    padding: 10px 16px;
    margin-bottom: 4px;
    border-radius: 8px;
    background: #161b22;
    border: 1px solid #21262d;
    align-items: flex-start;
  }}
  .timeline-event:hover {{ background: #1c2128; }}
  .timeline-school {{
    font-weight: 600;
    color: #fff;
    min-width: 160px;
  }}
  .timeline-type {{
    font-size: 12px;
    font-weight: 600;
    min-width: 130px;
  }}
  .timeline-type.sent {{ color: #58a6ff; }}
  .timeline-type.received {{ color: #3fb950; }}
  .timeline-notes {{
    font-size: 13px;
    color: #8b949e;
    white-space: normal;
    line-height: 1.4;
  }}

  /* Timeline Visuals */
  .tl-visuals {{
    max-width: 900px;
    margin: 0 auto 28px auto;
  }}
  .tl-panel {{
    background: #161b22;
    border: 1px solid #2d333b;
    border-radius: 12px;
    padding: 20px;
    margin-bottom: 20px;
  }}
  .tl-panel-title {{
    font-size: 11px;
    font-weight: 700;
    color: #8b949e;
    text-transform: uppercase;
    letter-spacing: 1px;
    margin-bottom: 14px;
  }}
  .tl-cumulative-svg {{ width: 100%; }}
  .tl-summary-cards {{
    display: flex;
    gap: 12px;
    margin-bottom: 20px;
    max-width: 900px;
    margin-left: auto;
    margin-right: auto;
  }}
  .tl-sum-card {{
    flex: 1;
    background: #161b22;
    border: 1px solid #2d333b;
    border-radius: 10px;
    padding: 14px;
    text-align: center;
  }}
  .tl-sum-val {{
    font-size: 28px;
    font-weight: 700;
    line-height: 1;
    margin-bottom: 3px;
  }}
  .tl-sum-label {{
    font-size: 10px;
    color: #8b949e;
    text-transform: uppercase;
    letter-spacing: 0.5px;
  }}

  /* Heatmap - GitHub style */
  .tl-heatmap-scroll {{
    overflow-x: auto;
    padding-bottom: 4px;
  }}
  .tl-heatmap-table {{
    border-spacing: 3px;
    border-collapse: separate;
  }}
  .tl-heatmap-table td {{
    padding: 0;
    white-space: nowrap;
  }}
  .tl-heat-cell {{
    width: 18px;
    height: 18px;
    border-radius: 4px;
    cursor: default;
    position: relative;
    transition: transform 0.12s, box-shadow 0.12s;
    display: inline-block;
  }}
  .tl-heat-cell:hover {{
    transform: scale(1.35);
    z-index: 2;
    box-shadow: 0 0 12px rgba(88,166,255,0.25);
  }}
  .tl-heat-0 {{ background: #161b22; outline: 1px solid #21262d; }}
  .tl-heat-s1 {{ background: rgba(88,166,255,0.18); }}
  .tl-heat-s2 {{ background: rgba(88,166,255,0.35); }}
  .tl-heat-s3 {{ background: rgba(88,166,255,0.55); }}
  .tl-heat-s4 {{ background: rgba(88,166,255,0.8); box-shadow: 0 0 6px rgba(88,166,255,0.2); }}
  .tl-heat-recv {{ background: rgba(63,185,80,0.55); }}
  .tl-heat-both {{
    background: linear-gradient(135deg, rgba(88,166,255,0.65) 45%, rgba(63,185,80,0.65) 55%);
  }}
  .tl-heat-future {{ background: transparent; outline: none; }}
  .tl-day-label {{
    font-size: 10px;
    color: #484f58;
    text-align: right;
    padding-right: 6px;
    vertical-align: middle;
  }}
  .tl-month-header {{
    font-size: 10px;
    color: #8b949e;
    font-weight: 600;
    text-align: left;
    padding-bottom: 2px;
  }}
  .tl-heat-tip {{
    display: none;
    position: absolute;
    bottom: 130%;
    left: 50%;
    transform: translateX(-50%);
    background: #1c2128;
    border: 1px solid #3d444d;
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 11px;
    white-space: nowrap;
    color: #e1e4e8;
    z-index: 10;
    box-shadow: 0 8px 24px rgba(0,0,0,0.5);
    pointer-events: none;
  }}
  .tl-heat-tip::after {{
    content: '';
    position: absolute;
    top: 100%;
    left: 50%;
    transform: translateX(-50%);
    border: 5px solid transparent;
    border-top-color: #3d444d;
  }}
  .tl-heat-cell:hover .tl-heat-tip {{ display: block; }}
  .tl-heat-legend {{
    display: flex;
    gap: 6px;
    margin-top: 14px;
    font-size: 10px;
    color: #484f58;
    align-items: center;
    flex-wrap: wrap;
  }}
  .tl-legend-swatch {{
    width: 14px;
    height: 14px;
    border-radius: 3px;
    display: inline-block;
  }}

  @media (max-width: 768px) {{
    .tl-heat-cell {{ width: 14px; height: 14px; }}
  }}

  /* Stats Section — Upgraded */
  .rr-wrap {{
    max-width: 940px;
    margin: 0 auto;
  }}
  .rr-summary {{
    display: flex;
    gap: 12px;
    margin-bottom: 24px;
  }}
  .rr-sum-card {{
    flex: 1;
    background: #161b22;
    border: 1px solid #2d333b;
    border-radius: 10px;
    padding: 16px;
    text-align: center;
  }}
  .rr-sum-val {{
    font-size: 30px;
    font-weight: 700;
    line-height: 1;
    margin-bottom: 4px;
  }}
  .rr-sum-label {{
    font-size: 10px;
    color: #8b949e;
    text-transform: uppercase;
    letter-spacing: 0.5px;
  }}
  .rr-row {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 20px;
    margin-bottom: 20px;
  }}
  .rr-panel {{
    background: #161b22;
    border: 1px solid #2d333b;
    border-radius: 12px;
    padding: 20px;
  }}
  .rr-panel-full {{
    grid-column: 1 / -1;
  }}
  .rr-panel-title {{
    font-size: 11px;
    font-weight: 700;
    color: #8b949e;
    text-transform: uppercase;
    letter-spacing: 1px;
    margin-bottom: 16px;
  }}
  /* Pipeline donut */
  .rr-pipeline {{
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 32px;
  }}
  .rr-donut-legend {{
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}
  .rr-legend-row {{
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    color: #e1e4e8;
  }}
  .rr-legend-dot {{
    width: 12px;
    height: 12px;
    border-radius: 3px;
    flex-shrink: 0;
  }}
  .rr-legend-count {{
    color: #8b949e;
    margin-left: auto;
    padding-left: 16px;
  }}
  /* Tier gauges */
  .rr-tier-grid {{
    display: flex;
    gap: 12px;
    justify-content: center;
    flex-wrap: wrap;
  }}
  .rr-tier-card {{
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 6px;
    min-width: 100px;
  }}
  .rr-tier-label {{
    font-size: 11px;
    color: #8b949e;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.5px;
  }}
  .rr-tier-count {{
    font-size: 11px;
    color: #484f58;
  }}
  /* Conference heat grid */
  .rr-conf-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
    gap: 8px;
  }}
  .rr-conf-item {{
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 8px 10px;
    border-radius: 8px;
    background: #0d1117;
    border: 1px solid #21262d;
    transition: border-color 0.2s;
  }}
  .rr-conf-item:hover {{ border-color: #3d444d; }}
  .rr-conf-name {{
    font-size: 12px;
    color: #e1e4e8;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    flex: 1;
  }}
  .rr-conf-badge {{
    font-size: 11px;
    font-weight: 700;
    padding: 2px 7px;
    border-radius: 6px;
    flex-shrink: 0;
  }}
  .rr-conf-bar {{
    height: 4px;
    border-radius: 2px;
    flex-shrink: 0;
    width: 50px;
    background: #21262d;
    overflow: hidden;
  }}
  .rr-conf-bar-fill {{
    height: 100%;
    border-radius: 2px;
    transition: width 0.4s;
  }}
  /* Division bars */
  .rr-div-row {{
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 12px;
  }}
  .rr-div-label {{
    width: 52px;
    font-size: 13px;
    font-weight: 600;
    color: #e1e4e8;
    text-align: right;
    flex-shrink: 0;
  }}
  .rr-div-bar {{
    flex: 1;
    height: 24px;
    background: #21262d;
    border-radius: 6px;
    overflow: hidden;
    position: relative;
  }}
  .rr-div-fill {{
    height: 100%;
    border-radius: 6px;
    position: absolute;
    left: 0;
    top: 0;
    transition: width 0.5s;
  }}
  .rr-div-text {{
    position: absolute;
    right: 8px;
    top: 50%;
    transform: translateY(-50%);
    font-size: 11px;
    color: #e1e4e8;
    font-weight: 600;
    text-shadow: 0 1px 3px rgba(0,0,0,0.5);
  }}
  /* State map */
  .rr-state-grid {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    justify-content: center;
  }}
  .rr-state-chip {{
    padding: 4px 10px;
    border-radius: 6px;
    font-size: 11px;
    font-weight: 600;
    border: 1px solid #21262d;
    transition: transform 0.15s;
  }}
  .rr-state-chip:hover {{ transform: scale(1.08); }}
  @media (max-width: 768px) {{
    .rr-row {{ grid-template-columns: 1fr; }}
    .rr-summary {{ flex-wrap: wrap; }}
    .rr-sum-card {{ min-width: calc(50% - 8px); }}
    .rr-pipeline {{ flex-direction: column; }}
    .rr-conf-grid {{ grid-template-columns: 1fr; }}
  }}

  /* Player Stats - Enhanced Visuals */
  .ps-hero {{
    display: grid;
    grid-template-columns: 240px 1fr;
    gap: 20px;
    margin-bottom: 28px;
  }}
  .ps-record-ring {{
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    background: #161b22;
    border: 1px solid #2d333b;
    border-radius: 16px;
    padding: 24px 16px;
  }}
  .ps-record-ring svg {{ margin-bottom: 8px; }}
  .ps-record-text {{ font-size: 13px; font-weight: 700; color: #8b949e; text-transform: uppercase; letter-spacing: 0.5px; margin-top: 4px; }}

  .ps-rings-grid {{
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    grid-template-rows: repeat(2, 1fr);
    gap: 12px;
  }}
  .ps-ring-card {{
    background: #161b22;
    border: 1px solid #2d333b;
    border-radius: 12px;
    padding: 14px;
    display: flex;
    align-items: center;
    gap: 12px;
    transition: border-color 0.2s, transform 0.2s;
  }}
  .ps-ring-card:hover {{ border-color: #3d444d; transform: translateY(-2px); }}
  .ps-ring-info {{ display: flex; flex-direction: column; }}
  .ps-ring-val {{ font-size: 22px; font-weight: 700; color: #fff; line-height: 1; }}
  .ps-ring-label {{ font-size: 10px; color: #8b949e; text-transform: uppercase; letter-spacing: 0.5px; margin-top: 2px; }}
  .ps-ring-sub {{ font-size: 11px; color: #484f58; margin-top: 1px; }}

  /* Player Stats Filters */
  .ps-filters {{
    display: flex;
    gap: 12px;
    margin-bottom: 24px;
    flex-wrap: wrap;
    align-items: center;
  }}
  .ps-filter-group {{
    display: flex;
    align-items: center;
    gap: 6px;
  }}
  .ps-filter-label {{
    font-size: 10px;
    font-weight: 700;
    color: #484f58;
    text-transform: uppercase;
    letter-spacing: 0.5px;
  }}
  .ps-toggle {{
    padding: 5px 12px;
    border-radius: 6px;
    border: 1px solid #2d333b;
    background: #161b22;
    color: #8b949e;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.15s;
  }}
  .ps-toggle:hover {{ border-color: #3d444d; color: #e1e4e8; }}
  .ps-toggle.active {{ background: #1c2333; border-color: #58a6ff; color: #58a6ff; }}
  .ps-toggle-W.active {{ border-color: #3fb950; color: #3fb950; background: rgba(63,185,80,0.1); }}
  .ps-toggle-L.active {{ border-color: #f85149; color: #f85149; background: rgba(248,81,73,0.1); }}
  .ps-toggle-D.active {{ border-color: #e3b341; color: #e3b341; background: rgba(227,179,65,0.1); }}
  .ps-toggle-ecnl.active {{ border-color: #e3b341; color: #e3b341; background: rgba(227,179,65,0.1); }}
  .ps-opp-select {{
    padding: 5px 10px;
    border-radius: 6px;
    border: 1px solid #2d333b;
    background: #161b22;
    color: #e1e4e8;
    font-size: 12px;
    outline: none;
    cursor: pointer;
    min-width: 180px;
    max-width: 260px;
  }}
  .ps-opp-select:focus {{ border-color: #58a6ff; }}
  .ps-opp-select option {{ background: #161b22; color: #e1e4e8; }}
  .ps-filter-count {{
    font-size: 11px;
    color: #484f58;
    margin-left: auto;
  }}
  .ps-filter-count strong {{ color: #58a6ff; }}
  .ps-reset-btn {{
    padding: 5px 10px;
    border-radius: 6px;
    border: 1px solid #2d333b;
    background: transparent;
    color: #484f58;
    font-size: 11px;
    cursor: pointer;
    transition: all 0.15s;
  }}
  .ps-reset-btn:hover {{ border-color: #f85149; color: #f85149; }}

  /* Form strip */
  .ps-form-section {{ margin-bottom: 28px; }}
  .ps-section-label {{
    font-size: 11px;
    font-weight: 700;
    color: #8b949e;
    text-transform: uppercase;
    letter-spacing: 1px;
    margin-bottom: 10px;
  }}
  .ps-form-strip {{ display: flex; gap: 3px; flex-wrap: wrap; }}
  .ps-form-block {{
    width: 34px; height: 34px;
    border-radius: 6px;
    display: flex; align-items: center; justify-content: center;
    font-size: 10px; font-weight: 700;
    cursor: default; position: relative;
    transition: transform 0.15s, box-shadow 0.15s;
  }}
  .ps-form-block:hover {{ transform: scale(1.25); z-index: 2; box-shadow: 0 4px 16px rgba(0,0,0,0.4); }}
  .ps-form-W {{ background: rgba(63,185,80,0.2); color: #3fb950; }}
  .ps-form-L {{ background: rgba(248,81,73,0.2); color: #f85149; }}
  .ps-form-D {{ background: rgba(227,179,65,0.2); color: #e3b341; }}
  .ps-form-tooltip {{
    display: none; position: absolute; bottom: 120%; left: 50%;
    transform: translateX(-50%);
    background: #1c2128; border: 1px solid #3d444d;
    border-radius: 8px; padding: 8px 12px;
    font-size: 11px; white-space: nowrap;
    color: #e1e4e8; z-index: 10; pointer-events: none;
    box-shadow: 0 8px 24px rgba(0,0,0,0.5);
  }}
  .ps-form-tooltip::after {{
    content: ''; position: absolute; top: 100%; left: 50%;
    transform: translateX(-50%);
    border: 5px solid transparent; border-top-color: #3d444d;
  }}
  .ps-form-block:hover .ps-form-tooltip {{ display: block; }}

  /* Charts row */
  .ps-charts-row {{
    display: grid;
    grid-template-columns: 1fr 320px;
    gap: 20px;
    margin-bottom: 28px;
  }}
  .ps-chart-panel {{
    background: #161b22;
    border: 1px solid #2d333b;
    border-radius: 12px;
    padding: 20px;
    overflow-x: auto;
  }}
  .ps-chart-title {{
    font-size: 11px; font-weight: 700;
    color: #8b949e; text-transform: uppercase;
    letter-spacing: 1px; margin-bottom: 16px;
  }}
  .ps-bar-chart {{
    display: flex; align-items: flex-end;
    gap: 3px; height: 130px;
    min-width: fit-content;
  }}
  .ps-bar-group {{
    display: flex; flex-direction: column;
    align-items: center; gap: 0; min-width: 24px;
    position: relative;
  }}
  .ps-bar-stack {{
    display: flex; flex-direction: column-reverse;
    width: 20px; border-radius: 3px 3px 0 0;
    overflow: hidden;
  }}
  .ps-bar-g {{ background: #58a6ff; min-height: 0; }}
  .ps-bar-a {{ background: #a371f7; min-height: 0; }}
  .ps-bar-opp-label {{
    font-size: 7px; color: #484f58;
    writing-mode: vertical-rl; text-orientation: mixed;
    max-height: 55px; overflow: hidden;
    transform: rotate(180deg); margin-top: 4px;
  }}
  .ps-bar-group:hover .ps-bar-stack {{ opacity: 0.85; }}
  .ps-bar-group .ps-bar-tip {{
    display: none; position: absolute; bottom: 105%;
    background: #1c2128; border: 1px solid #3d444d;
    border-radius: 6px; padding: 6px 10px;
    font-size: 11px; white-space: nowrap; color: #e1e4e8;
    z-index: 10; box-shadow: 0 4px 12px rgba(0,0,0,0.4);
  }}
  .ps-bar-group:hover .ps-bar-tip {{ display: block; }}

  .ps-legend {{
    display: flex; gap: 14px; margin-bottom: 12px; font-size: 11px;
  }}
  .ps-legend-item {{ display: flex; align-items: center; gap: 5px; color: #8b949e; }}
  .ps-legend-dot {{ width: 10px; height: 10px; border-radius: 2px; }}

  /* Radar chart */
  .ps-radar-container {{ display: flex; flex-direction: column; align-items: center; }}

  /* Goal involvement bar */
  .ps-involvement {{
    background: #161b22; border: 1px solid #2d333b;
    border-radius: 12px; padding: 18px 20px;
    margin-bottom: 28px;
    display: flex; align-items: center; gap: 20px;
  }}
  .ps-involvement-pct {{
    font-size: 32px; font-weight: 800;
    background: linear-gradient(135deg, #58a6ff, #a371f7);
    -webkit-background-clip: text; -webkit-text-fill-color: transparent;
    background-clip: text;
    min-width: 72px; text-align: center;
  }}
  .ps-involvement-mid {{ flex: 1; }}
  .ps-involvement-text {{ font-size: 13px; color: #e1e4e8; margin-bottom: 6px; }}
  .ps-involvement-bar {{
    height: 10px; background: #21262d;
    border-radius: 5px; overflow: hidden;
  }}
  .ps-involvement-fill {{
    height: 100%; border-radius: 5px;
    background: linear-gradient(90deg, #58a6ff, #a371f7);
    transition: width 1.2s cubic-bezier(0.22, 1, 0.36, 1);
  }}
  .ps-involvement-detail {{ font-size: 11px; color: #484f58; white-space: nowrap; }}

  /* Heat map game log */
  .gl-W {{ color: #3fb950; font-weight: 700; }}
  .gl-L {{ color: #f85149; font-weight: 700; }}
  .gl-D {{ color: #e3b341; font-weight: 700; }}
  .gl-home {{ font-size: 9px; color: #484f58; margin-left: 4px; font-weight: 400; }}
  .gl-score {{ font-weight: 600; color: #e1e4e8; }}
  .gl-heat-0 {{ color: #484f58; }}
  .gl-heat-1 {{ color: #8b949e; }}
  .gl-heat-2 {{ color: #58a6ff; }}
  .gl-heat-3 {{ color: #58a6ff; font-weight: 600; }}
  .gl-heat-4 {{ color: #79c0ff; font-weight: 700; text-shadow: 0 0 8px rgba(88,166,255,0.3); }}
  .gl-goal-cell {{ color: #58a6ff; font-weight: 700; }}
  .gl-assist-cell {{ color: #a371f7; font-weight: 700; }}
  .gl-zero {{ color: #2d333b; }}
  tbody tr.gl-row-W {{ border-left: 3px solid rgba(63,185,80,0.4); }}
  tbody tr.gl-row-L {{ border-left: 3px solid rgba(248,81,73,0.3); }}
  tbody tr.gl-row-D {{ border-left: 3px solid rgba(227,179,65,0.3); }}

  /* SVG animations */
  @keyframes ring-fill {{
    from {{ stroke-dashoffset: var(--ring-circumference); }}
    to {{ stroke-dashoffset: var(--ring-target); }}
  }}
  .ps-ring-progress {{
    animation: ring-fill 1.2s cubic-bezier(0.22, 1, 0.36, 1) forwards;
    stroke-dashoffset: var(--ring-circumference);
  }}
  @keyframes fade-up {{
    from {{ opacity: 0; transform: translateY(12px); }}
    to {{ opacity: 1; transform: translateY(0); }}
  }}
  .ps-animate {{ animation: fade-up 0.5s ease forwards; opacity: 0; }}

  @media (max-width: 900px) {{
    .ps-hero {{ grid-template-columns: 1fr; }}
    .ps-rings-grid {{ grid-template-columns: repeat(2, 1fr); }}
    .ps-charts-row {{ grid-template-columns: 1fr; }}
  }}

  .footer {{
    text-align: center;
    margin-top: 24px;
    padding-top: 16px;
    border-top: 1px solid #2d333b;
    color: #484f58;
    font-size: 12px;
  }}

  @media (max-width: 768px) {{
    body {{ padding: 12px; }}
    .stats-row {{ gap: 8px; }}
    .stat-card {{ padding: 12px; min-width: 70px; }}
    .stat-card .number {{ font-size: 24px; }}
    td, thead th {{ padding: 6px 8px; font-size: 12px; }}
    .rr-row {{ grid-template-columns: 1fr; }}
    .timeline-event {{ flex-direction: column; gap: 4px; }}
  }}
</style>
</head>
<body>

<div class="header">
  <h1>Kendall Neary Recruiting Dashboard</h1>
  <p>Class of 2031 | Florida Kraze Krush ECNL</p>
  <p class="updated">Last updated: {now}</p>
</div>

<div class="tabs">
  <button class="tab active" data-tab="schools">Schools</button>
  <button class="tab" data-tab="timeline">Timeline</button>
  <button class="tab" data-tab="stats">Response Rates</button>
  <button class="tab" data-tab="playerstats">Player Stats</button>
</div>

<!-- SCHOOLS TAB -->
<div class="tab-content active" id="tab-schools">
  <div class="stats-row" id="statsRow">
    <div class="stat-card stat-total" data-filter="all">
      <div class="number" id="totalCount">0</div>
      <div class="label">Total</div>
    </div>
    <div class="stat-card stat-emailed" data-filter="emailed">
      <div class="number" id="emailedCount">0</div>
      <div class="label">Emailed</div>
    </div>
    <div class="stat-card stat-responded" data-filter="responded">
      <div class="number" id="respondedCount">0</div>
      <div class="label">Responded</div>
    </div>
    <div class="stat-card stat-not-contacted" data-filter="not_contacted">
      <div class="number" id="notContactedCount">0</div>
      <div class="label">Not Contacted</div>
    </div>
  </div>

  <div class="controls">
    <input type="text" class="search-box" id="searchBox" placeholder="Search school, coach, conference, or state...">
    <select class="filter-select" id="divisionFilter">
      <option value="">All Divisions</option>
      <option value="D1">D1</option>
      <option value="D2">D2</option>
      <option value="D3">D3</option>
      <option value="NAIA">NAIA</option>
      <option value="NJCAA">NJCAA</option>
    </select>
    <select class="filter-select" id="conferenceFilter">
      <option value="">All Conferences</option>
    </select>
    <select class="filter-select" id="tierFilter">
      <option value="">All Tiers</option>
      <option value="1">Tier 1</option>
      <option value="2">Tier 2</option>
      <option value="3">Tier 3</option>
      <option value="4">Tier 4</option>
      <option value="5">Tier 5</option>
    </select>
  </div>

  <div class="table-container">
    <table>
      <thead>
        <tr>
          <th data-sort="name">School <span class="sort-arrow">&#9650;</span></th>
          <th data-sort="division">Div <span class="sort-arrow">&#9650;</span></th>
          <th data-sort="conference">Conference <span class="sort-arrow">&#9650;</span></th>
          <th data-sort="state">State <span class="sort-arrow">&#9650;</span></th>
          <th data-sort="tier">Tier <span class="sort-arrow">&#9650;</span></th>
          <th data-sort="coach">Coach <span class="sort-arrow">&#9650;</span></th>
          <th data-sort="interest">Interest <span class="sort-arrow">&#9650;</span></th>
          <th data-sort="status">Status <span class="sort-arrow">&#9650;</span></th>
          <th data-sort="responseType">Reply Type <span class="sort-arrow">&#9650;</span></th>
          <th data-sort="hasCamp">Camp <span class="sort-arrow">&#9650;</span></th>
          <th data-sort="lastContact">Last Contact <span class="sort-arrow">&#9650;</span></th>
        </tr>
      </thead>
      <tbody id="tableBody"></tbody>
    </table>
    <div class="empty-state" id="emptyState" style="display:none;">No schools match your filters.</div>
  </div>
</div>

<!-- TIMELINE TAB -->
<div class="tab-content" id="tab-timeline">
  <div id="timelineSummary"></div>
  <div id="timelineVisuals"></div>
  <div class="timeline" id="timelineContainer"></div>
</div>

<!-- STATS TAB -->
<div class="tab-content" id="tab-stats">
  <div class="rr-wrap" id="rrContent"></div>
</div>

<!-- PLAYER STATS TAB -->
<div class="tab-content" id="tab-playerstats">
  <div id="psFilters"></div>
  <div id="playerStatsContent"></div>
</div>

<div class="footer">
  Kendall Neary | kendallsneary2031@gmail.com | Florida Kraze Krush ECNL Southeast
</div>

<script>
const schools = {schools_json};
const events = {events_json};
const tierStats = {tier_stats_json};
const divStats = {div_stats_json};
const playerStats = {player_stats_json};

// ——— SCHOOLS TAB ———
let currentFilter = 'all';
let currentSort = {{ key: 'name', dir: 'asc' }};
let searchTerm = '';
let conferenceFilter = '';
let tierFilter = '';
let divisionFilter = '';

const conferences = [...new Set(schools.map(s => s.conference))].sort();
const confSelect = document.getElementById('conferenceFilter');
conferences.forEach(c => {{
  const opt = document.createElement('option');
  opt.value = c; opt.textContent = c;
  confSelect.appendChild(opt);
}});

function updateStats() {{
  document.getElementById('totalCount').textContent = schools.length;
  document.getElementById('emailedCount').textContent = schools.filter(s => s.status === 'emailed').length;
  document.getElementById('respondedCount').textContent = schools.filter(s => s.status === 'responded').length;
  document.getElementById('notContactedCount').textContent = schools.filter(s => s.status === 'not_contacted').length;
}}

function daysSince(dateStr) {{
  if (!dateStr) return 999;
  const d = new Date(dateStr);
  const now = new Date();
  return Math.floor((now - d) / 86400000);
}}

function getFiltered() {{
  return schools.filter(s => {{
    if (currentFilter !== 'all' && s.status !== currentFilter) return false;
    if (conferenceFilter && s.conference !== conferenceFilter) return false;
    if (tierFilter && s.tier !== tierFilter) return false;
    if (divisionFilter && s.division !== divisionFilter) return false;
    if (searchTerm) {{
      const t = searchTerm.toLowerCase();
      return s.name.toLowerCase().includes(t) ||
             s.coach.toLowerCase().includes(t) ||
             s.conference.toLowerCase().includes(t) ||
             s.state.toLowerCase().includes(t) ||
             s.email.toLowerCase().includes(t);
    }}
    return true;
  }}).sort((a, b) => {{
    let av = a[currentSort.key];
    let bv = b[currentSort.key];
    if (av === undefined || av === null) av = '';
    if (bv === undefined || bv === null) bv = '';
    if (currentSort.key === 'tier' || currentSort.key === 'campCount') {{
      av = parseInt(av) || 99; bv = parseInt(bv) || 99;
    }} else if (currentSort.key === 'hasCamp') {{
      av = a.hasCamp ? 0 : 1; bv = b.hasCamp ? 0 : 1;
    }} else {{
      av = String(av).toLowerCase(); bv = String(bv).toLowerCase();
    }}
    if (av < bv) return currentSort.dir === 'asc' ? -1 : 1;
    if (av > bv) return currentSort.dir === 'asc' ? 1 : -1;
    return 0;
  }});
}}

function respBadge(type) {{
  if (!type) return '';
  const map = {{
    'personal': '<span class="resp-badge resp-personal">Personal</span>',
    'auto': '<span class="resp-badge resp-auto">Auto</span>',
    'camp invite': '<span class="resp-badge resp-camp">Camp Invite</span>',
    'personal + camp': '<span class="resp-badge resp-personal-camp">Personal + Camp</span>',
  }};
  return map[type] || '';
}}

function render() {{
  const filtered = getFiltered();
  const tbody = document.getElementById('tableBody');
  const empty = document.getElementById('emptyState');
  if (filtered.length === 0) {{
    tbody.innerHTML = '';
    empty.style.display = 'block';
    return;
  }}
  empty.style.display = 'none';
  tbody.innerHTML = filtered.map(s => {{
    const days = daysSince(s.lastContact);
    const dateClass = days > 21 ? 'date-cell date-old' : 'date-cell';
    const campHtml = s.hasCamp
      ? `<span class="camp-badge">&#9733; ${{s.campCount}}</span>`
      : '<span style="color:#484f58">--</span>';
    return `<tr>
      <td class="school-name">${{s.name}}</td>
      <td><span class="div-badge div-${{s.division}}">${{s.division}}</span></td>
      <td>${{s.conference}}</td>
      <td>${{s.state}}</td>
      <td><span class="tier-badge tier-${{s.tier}}">${{s.tier}}</span></td>
      <td>${{s.coach || '<span style="color:#484f58">--</span>'}}</td>
      <td><span class="interest-${{s.interest}}">${{s.interest}}</span></td>
      <td><span class="badge badge-${{s.status}}">${{s.status.replace('_', ' ')}}</span></td>
      <td>${{respBadge(s.responseType)}}</td>
      <td>${{campHtml}}</td>
      <td class="${{dateClass}}">${{s.lastContact || '--'}}</td>
    </tr>`;
  }}).join('');
}}

document.getElementById('searchBox').addEventListener('input', e => {{ searchTerm = e.target.value; render(); }});
document.getElementById('conferenceFilter').addEventListener('change', e => {{ conferenceFilter = e.target.value; render(); }});
document.getElementById('tierFilter').addEventListener('change', e => {{ tierFilter = e.target.value; render(); }});
document.getElementById('divisionFilter').addEventListener('change', e => {{ divisionFilter = e.target.value; render(); }});

document.querySelectorAll('.stat-card').forEach(card => {{
  card.addEventListener('click', () => {{
    const filter = card.dataset.filter;
    currentFilter = currentFilter === filter ? 'all' : filter;
    document.querySelectorAll('.stat-card').forEach(c => c.classList.remove('active'));
    if (currentFilter !== 'all') card.classList.add('active');
    render();
  }});
}});

document.querySelectorAll('thead th[data-sort]').forEach(th => {{
  th.addEventListener('click', () => {{
    const key = th.dataset.sort;
    if (currentSort.key === key) {{
      currentSort.dir = currentSort.dir === 'asc' ? 'desc' : 'asc';
    }} else {{
      currentSort = {{ key, dir: 'asc' }};
    }}
    document.querySelectorAll('thead th').forEach(t => t.classList.remove('sorted'));
    th.classList.add('sorted');
    th.querySelector('.sort-arrow').innerHTML = currentSort.dir === 'asc' ? '&#9650;' : '&#9660;';
    render();
  }});
}});

// ——— TIMELINE TAB ———
function isReceived(e) {{
  const t = e.type.toLowerCase();
  return t.includes('reply') || t.includes('response') || t.includes('received');
}}

function renderTimeline() {{
  // --- Classify events ---
  const validEvents = events.filter(e => e.date);
  const sentEvents = validEvents.filter(e => !isReceived(e));
  const recvEvents = validEvents.filter(e => isReceived(e));

  // --- Summary cards ---
  const uniqueDates = [...new Set(validEvents.map(e => e.date))].sort();
  const firstDate = uniqueDates[0] || '';
  const lastDate = uniqueDates[uniqueDates.length - 1] || '';
  const daySpan = firstDate && lastDate ? Math.ceil((new Date(lastDate) - new Date(firstDate)) / 86400000) + 1 : 0;

  document.getElementById('timelineSummary').innerHTML = `<div class="tl-summary-cards">
    <div class="tl-sum-card"><div class="tl-sum-val" style="color:#58a6ff">${{sentEvents.length}}</div><div class="tl-sum-label">Emails Sent</div></div>
    <div class="tl-sum-card"><div class="tl-sum-val" style="color:#3fb950">${{recvEvents.length}}</div><div class="tl-sum-label">Replies Received</div></div>
    <div class="tl-sum-card"><div class="tl-sum-val" style="color:#e1e4e8">${{uniqueDates.length}}</div><div class="tl-sum-label">Active Days</div></div>
    <div class="tl-sum-card"><div class="tl-sum-val" style="color:#a371f7">${{daySpan}}</div><div class="tl-sum-label">Day Span</div></div>
  </div>`;

  // --- Build date maps ---
  const sentByDate = {{}};
  const recvByDate = {{}};
  sentEvents.forEach(e => {{ sentByDate[e.date] = (sentByDate[e.date] || 0) + 1; }});
  recvEvents.forEach(e => {{ recvByDate[e.date] = (recvByDate[e.date] || 0) + 1; }});

  // --- Cumulative chart (SVG area chart) ---
  const allDates = [...new Set(validEvents.map(e => e.date))].sort();
  let cumSent = 0, cumRecv = 0;
  const cumData = allDates.map(d => {{
    cumSent += sentByDate[d] || 0;
    cumRecv += recvByDate[d] || 0;
    return {{ date: d, sent: cumSent, recv: cumRecv }};
  }});

  const chartW = 860, chartH = 160, padL = 40, padR = 10, padT = 10, padB = 25;
  const plotW = chartW - padL - padR;
  const plotH = chartH - padT - padB;
  const maxVal = Math.max(cumData[cumData.length - 1]?.sent || 1, 1);
  const xScale = (i) => padL + (plotW * i / Math.max(cumData.length - 1, 1));
  const yScale = (v) => padT + plotH - (plotH * v / maxVal);

  let sentPath = '', recvPath = '', sentArea = '', recvArea = '';
  cumData.forEach((d, i) => {{
    const x = xScale(i).toFixed(1);
    const ys = yScale(d.sent).toFixed(1);
    const yr = yScale(d.recv).toFixed(1);
    sentPath += (i === 0 ? 'M' : 'L') + `${{x}},${{ys}}`;
    recvPath += (i === 0 ? 'M' : 'L') + `${{x}},${{yr}}`;
  }});
  // Areas
  const baseY = yScale(0);
  sentArea = sentPath + `L${{xScale(cumData.length-1).toFixed(1)}},${{baseY}}L${{padL}},${{baseY}}Z`;
  recvArea = recvPath + `L${{xScale(cumData.length-1).toFixed(1)}},${{baseY}}L${{padL}},${{baseY}}Z`;

  // Y-axis grid lines
  let gridLines = '';
  const yTicks = [0, Math.round(maxVal * 0.25), Math.round(maxVal * 0.5), Math.round(maxVal * 0.75), maxVal];
  yTicks.forEach(v => {{
    const y = yScale(v).toFixed(1);
    gridLines += `<line x1="${{padL}}" y1="${{y}}" x2="${{chartW - padR}}" y2="${{y}}" stroke="#21262d" stroke-width="1"/>`;
    gridLines += `<text x="${{padL - 6}}" y="${{y}}" fill="#484f58" font-size="9" text-anchor="end" dominant-baseline="middle">${{v}}</text>`;
  }});

  // Month labels on x-axis
  let monthLabels = '';
  let lastMonth = '';
  cumData.forEach((d, i) => {{
    const m = d.date.substring(0, 7); // YYYY-MM
    if (m !== lastMonth) {{
      const x = xScale(i);
      const label = new Date(d.date + 'T00:00:00').toLocaleDateString('en-US', {{ month: 'short' }});
      monthLabels += `<text x="${{x}}" y="${{chartH - 4}}" fill="#484f58" font-size="9" text-anchor="middle">${{label}}</text>`;
      lastMonth = m;
    }}
  }});

  const cumSvg = `<svg class="tl-cumulative-svg" viewBox="0 0 ${{chartW}} ${{chartH}}">
    ${{gridLines}}
    <path d="${{sentArea}}" fill="rgba(88,166,255,0.08)" />
    <path d="${{recvArea}}" fill="rgba(63,185,80,0.08)" />
    <path d="${{sentPath}}" fill="none" stroke="#58a6ff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
    <path d="${{recvPath}}" fill="none" stroke="#3fb950" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
    ${{monthLabels}}
  </svg>
  <div class="ps-legend" style="margin-top:8px">
    <div class="ps-legend-item"><div class="ps-legend-dot" style="background:#58a6ff"></div>Sent</div>
    <div class="ps-legend-item"><div class="ps-legend-dot" style="background:#3fb950"></div>Replies</div>
  </div>`;

  // --- Activity heatmap (table-based, GitHub-style) ---
  const startDate = new Date(firstDate + 'T00:00:00');
  const today = new Date();
  // Align grid start to Sunday (GitHub convention: columns = weeks, rows = Sun-Sat)
  const startDay = startDate.getDay(); // 0=Sun
  const gridStart = new Date(startDate);
  gridStart.setDate(gridStart.getDate() - startDay);

  // Build week columns
  let weeks = [];
  let current = new Date(gridStart);
  while (current <= today) {{
    let week = [];
    for (let d = 0; d < 7; d++) {{
      const dateStr = current.toISOString().split('T')[0];
      const sent = sentByDate[dateStr] || 0;
      const recv = recvByDate[dateStr] || 0;
      const inRange = current >= startDate && current <= today;
      week.push({{ date: dateStr, sent, recv, inRange, month: current.getMonth(), year: current.getFullYear() }});
      current.setDate(current.getDate() + 1);
    }}
    weeks.push(week);
  }}

  // Build month header row (colspan spans)
  const dayLabels = ['Sun','Mon','','Wed','','Fri',''];
  let monthCells = '<td></td>'; // empty for day-label column
  let prevMonth = -1;
  let spanCount = 0;
  let monthRuns = [];
  weeks.forEach((week, wi) => {{
    // Use the first in-range day in the week to tag the month
    const rep = week.find(d => d.inRange) || week[0];
    const m = rep.month;
    if (m === prevMonth || prevMonth === -1) {{
      spanCount++;
      if (prevMonth === -1) prevMonth = m;
    }} else {{
      monthRuns.push({{ month: prevMonth, year: week[0].year, span: spanCount }});
      prevMonth = m;
      spanCount = 1;
    }}
    if (wi === weeks.length - 1) monthRuns.push({{ month: m, year: rep.year, span: spanCount }});
  }});
  const monthNames = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  monthRuns.forEach(r => {{
    monthCells += `<td class="tl-month-header" colspan="${{r.span}}">${{monthNames[r.month]}}</td>`;
  }});

  // Build heatmap rows (7 rows for Sun-Sat)
  let heatRows = '';
  for (let row = 0; row < 7; row++) {{
    heatRows += '<tr>';
    heatRows += `<td class="tl-day-label">${{dayLabels[row]}}</td>`;
    weeks.forEach(week => {{
      const day = week[row];
      if (!day || !day.inRange) {{
        heatRows += '<td><div class="tl-heat-cell tl-heat-future"></div></td>';
        return;
      }}
      let cls = 'tl-heat-0';
      if (day.sent > 0 && day.recv > 0) cls = 'tl-heat-both';
      else if (day.recv > 0) cls = 'tl-heat-recv';
      else if (day.sent >= 20) cls = 'tl-heat-s4';
      else if (day.sent >= 10) cls = 'tl-heat-s3';
      else if (day.sent >= 3) cls = 'tl-heat-s2';
      else if (day.sent >= 1) cls = 'tl-heat-s1';

      const tipLines = [];
      tipLines.push(`<strong>${{new Date(day.date + 'T12:00:00').toLocaleDateString('en-US', {{weekday:'short', month:'short', day:'numeric'}})}}</strong>`);
      if (day.sent > 0) tipLines.push(`${{day.sent}} email${{day.sent > 1 ? 's' : ''}} sent`);
      if (day.recv > 0) tipLines.push(`${{day.recv}} repl${{day.recv > 1 ? 'ies' : 'y'}}`);
      if (day.sent === 0 && day.recv === 0) tipLines.push('No activity');

      heatRows += `<td><div class="tl-heat-cell ${{cls}}"><div class="tl-heat-tip">${{tipLines.join('<br>')}}</div></div></td>`;
    }});
    heatRows += '</tr>';
  }}

  const heatmapHtml = `<div class="tl-heatmap-scroll">
    <table class="tl-heatmap-table">
      <tr>${{monthCells}}</tr>
      ${{heatRows}}
    </table>
  </div>
  <div class="tl-heat-legend">
    <span>Less</span>
    <span class="tl-legend-swatch tl-heat-0" style="outline:1px solid #21262d"></span>
    <span class="tl-legend-swatch tl-heat-s1"></span>
    <span class="tl-legend-swatch tl-heat-s2"></span>
    <span class="tl-legend-swatch tl-heat-s3"></span>
    <span class="tl-legend-swatch tl-heat-s4"></span>
    <span>More</span>
    <span style="margin-left:12px"><span class="tl-legend-swatch tl-heat-recv"></span> Reply</span>
    <span><span class="tl-legend-swatch tl-heat-both"></span> Both</span>
  </div>`;

  // --- Combine visuals ---
  document.getElementById('timelineVisuals').innerHTML = `<div class="tl-visuals">
    <div class="tl-panel">
      <div class="tl-panel-title">Cumulative Outreach</div>
      ${{cumSvg}}
    </div>
    <div class="tl-panel">
      <div class="tl-panel-title">Outreach Activity</div>
      ${{heatmapHtml}}
    </div>
  </div>`;

  // --- Scrollable timeline (existing) ---
  const container = document.getElementById('timelineContainer');
  const grouped = {{}};
  validEvents.forEach(e => {{
    if (!grouped[e.date]) grouped[e.date] = [];
    grouped[e.date].push(e);
  }});
  const dates = Object.keys(grouped).sort().reverse();
  container.innerHTML = dates.map(date => {{
    const evts = grouped[date];
    return `<div class="timeline-date-group">
      <div class="timeline-date">${{date}}</div>
      ${{evts.map(e => {{
        const typeClass = isReceived(e) ? 'received' : 'sent';
        return `<div class="timeline-event">
          <div class="timeline-school">${{e.school}}</div>
          <div class="timeline-type ${{typeClass}}">${{e.type}}</div>
          <div class="timeline-notes">${{e.notes}}</div>
        </div>`;
      }}).join('')}}
    </div>`;
  }}).join('');
}}

// ——— STATS TAB ———
function rrRing(r, stroke, pct, color, size) {{
  const circ = 2 * Math.PI * r;
  const offset = circ * (1 - pct / 100);
  return `<svg width="${{size}}" height="${{size}}" viewBox="0 0 ${{size}} ${{size}}">
    <circle cx="${{size/2}}" cy="${{size/2}}" r="${{r}}" fill="none" stroke="#21262d" stroke-width="${{stroke}}"/>
    <circle cx="${{size/2}}" cy="${{size/2}}" r="${{r}}" fill="none" stroke="${{color}}" stroke-width="${{stroke}}"
      stroke-dasharray="${{circ}}" stroke-dashoffset="${{offset}}" stroke-linecap="round"
      transform="rotate(-90 ${{size/2}} ${{size/2}})" style="transition: stroke-dashoffset 0.6s ease;"/>
    <text x="${{size/2}}" y="${{size/2}}" text-anchor="middle" dominant-baseline="central"
      fill="${{color}}" font-size="${{size > 80 ? 18 : 14}}" font-weight="700">${{Math.round(pct)}}%</text>
  </svg>`;
}}

function renderStats() {{
  const el = document.getElementById('rrContent');
  const total = schools.length;
  const emailed = schools.filter(s => s.status === 'emailed' || s.status === 'responded').length;
  const responded = schools.filter(s => s.status === 'responded').length;
  const notContacted = schools.filter(s => s.status === 'not_contacted').length;
  const withCamp = schools.filter(s => s.hasCamp).length;
  const overallPct = emailed > 0 ? Math.round((responded / emailed) * 100) : 0;

  // --- Summary cards ---
  let html = `<div class="rr-summary">
    <div class="rr-sum-card"><div class="rr-sum-val" style="color:#e1e4e8">${{total}}</div><div class="rr-sum-label">Total Programs</div></div>
    <div class="rr-sum-card"><div class="rr-sum-val" style="color:#58a6ff">${{emailed}}</div><div class="rr-sum-label">Contacted</div></div>
    <div class="rr-sum-card"><div class="rr-sum-val" style="color:#3fb950">${{responded}}</div><div class="rr-sum-label">Replied</div></div>
    <div class="rr-sum-card"><div class="rr-sum-val" style="color:#f0883e">${{withCamp}}</div><div class="rr-sum-label">Camp Invites</div></div>
  </div>`;

  // --- Row 1: Pipeline donut + Overall rate ring ---
  const contacted = emailed;
  const emailedOnly = contacted - responded;
  const slices = [
    {{ label: 'Responded', count: responded, color: '#3fb950' }},
    {{ label: 'Emailed (no reply)', count: emailedOnly, color: '#58a6ff' }},
    {{ label: 'Not Contacted', count: notContacted, color: '#484f58' }},
  ];
  let donutSvg = '';
  const donutR = 60, donutStroke = 18, donutSize = 170;
  const donutCirc = 2 * Math.PI * donutR;
  let cumOffset = 0;
  slices.forEach(sl => {{
    const frac = total > 0 ? sl.count / total : 0;
    const len = donutCirc * frac;
    donutSvg += `<circle cx="${{donutSize/2}}" cy="${{donutSize/2}}" r="${{donutR}}" fill="none"
      stroke="${{sl.color}}" stroke-width="${{donutStroke}}"
      stroke-dasharray="${{len}} ${{donutCirc - len}}" stroke-dashoffset="${{-cumOffset}}"
      transform="rotate(-90 ${{donutSize/2}} ${{donutSize/2}})" style="transition: all 0.6s;"/>`;
    cumOffset += len;
  }});
  const legend = slices.map(sl => `<div class="rr-legend-row">
    <div class="rr-legend-dot" style="background:${{sl.color}}"></div>
    ${{sl.label}}
    <span class="rr-legend-count">${{sl.count}}</span>
  </div>`).join('');

  html += `<div class="rr-row">
    <div class="rr-panel">
      <div class="rr-panel-title">Outreach Pipeline</div>
      <div class="rr-pipeline">
        <svg width="${{donutSize}}" height="${{donutSize}}" viewBox="0 0 ${{donutSize}} ${{donutSize}}">
          ${{donutSvg}}
          <text x="${{donutSize/2}}" y="${{donutSize/2 - 6}}" text-anchor="middle" fill="#e1e4e8" font-size="22" font-weight="700">${{total}}</text>
          <text x="${{donutSize/2}}" y="${{donutSize/2 + 12}}" text-anchor="middle" fill="#8b949e" font-size="10">PROGRAMS</text>
        </svg>
        <div class="rr-donut-legend">${{legend}}</div>
      </div>
    </div>
    <div class="rr-panel">
      <div class="rr-panel-title">Overall Response Rate</div>
      <div style="display:flex; justify-content:center; align-items:center; flex-direction:column; gap:8px; padding:8px 0;">
        ${{rrRing(55, 12, overallPct, '#3fb950', 140)}}
        <div style="font-size:11px; color:#8b949e;">${{responded}} of ${{emailed}} contacted</div>
      </div>
    </div>
  </div>`;

  // --- Row 2: Tier gauges + Division bars ---
  const tierOrder = ['1','2','3','4','5'];
  const tierColors = {{ '1': '#f0883e', '2': '#d2a8ff', '3': '#58a6ff', '4': '#3fb950', '5': '#8b949e' }};
  const tierGauges = tierOrder.map(t => {{
    const s = tierStats[t] || {{total:0, responded:0}};
    const pct = s.total > 0 ? Math.round((s.responded / s.total) * 100) : 0;
    return `<div class="rr-tier-card">
      ${{rrRing(28, 6, pct, tierColors[t], 70)}}
      <div class="rr-tier-label" style="color:${{tierColors[t]}}">Tier ${{t}}</div>
      <div class="rr-tier-count">${{s.responded}}/${{s.total}}</div>
    </div>`;
  }}).join('');

  const divOrder = ['D1','D2','D3','NAIA','NJCAA'];
  const divColors = {{ 'D1': '#58a6ff', 'D2': '#3fb950', 'D3': '#d2a8ff', 'NAIA': '#f0883e', 'NJCAA': '#8b949e' }};
  const maxDiv = Math.max(...divOrder.map(d => (divStats[d] || {{total:0}}).total), 1);
  const divBars = divOrder.map(d => {{
    const s = divStats[d] || {{total:0, responded:0}};
    if (s.total === 0) return '';
    const pct = Math.round((s.responded / s.total) * 100);
    const barW = Math.round((s.total / maxDiv) * 100);
    return `<div class="rr-div-row">
      <div class="rr-div-label">${{d}}</div>
      <div class="rr-div-bar">
        <div class="rr-div-fill" style="width:${{barW}}%; background:${{divColors[d]}}44;"></div>
        <div class="rr-div-fill" style="width:${{Math.round(barW * pct / 100)}}%; background:${{divColors[d]}};"></div>
        <div class="rr-div-text">${{s.responded}}/${{s.total}} (${{pct}}%)</div>
      </div>
    </div>`;
  }}).join('');

  html += `<div class="rr-row">
    <div class="rr-panel">
      <div class="rr-panel-title">Response Rate by Tier</div>
      <div class="rr-tier-grid">${{tierGauges}}</div>
    </div>
    <div class="rr-panel">
      <div class="rr-panel-title">Response Rate by Division</div>
      ${{divBars}}
    </div>
  </div>`;

  // --- Row 3: Conference heat grid ---
  const confStats = {{}};
  schools.forEach(s => {{
    if (!confStats[s.conference]) confStats[s.conference] = {{total:0, responded:0}};
    confStats[s.conference].total++;
    if (s.status === 'responded') confStats[s.conference].responded++;
  }});
  const confSorted = Object.entries(confStats)
    .filter(([c, s]) => s.total > 0)
    .sort((a,b) => {{
      const pA = a[1].total > 0 ? a[1].responded / a[1].total : 0;
      const pB = b[1].total > 0 ? b[1].responded / b[1].total : 0;
      return pB - pA || b[1].total - a[1].total;
    }});
  const confItems = confSorted.map(([conf, s]) => {{
    const pct = Math.round((s.responded / s.total) * 100);
    let bgColor, txtColor;
    if (pct >= 50) {{ bgColor = 'rgba(63,185,80,0.15)'; txtColor = '#3fb950'; }}
    else if (pct > 0) {{ bgColor = 'rgba(88,166,255,0.1)'; txtColor = '#58a6ff'; }}
    else {{ bgColor = 'rgba(139,148,158,0.06)'; txtColor = '#484f58'; }}
    return `<div class="rr-conf-item">
      <div class="rr-conf-name" title="${{conf}}">${{conf}}</div>
      <div class="rr-conf-bar"><div class="rr-conf-bar-fill" style="width:${{pct}}%; background:${{txtColor}};"></div></div>
      <div class="rr-conf-badge" style="background:${{bgColor}}; color:${{txtColor}}">${{s.responded}}/${{s.total}}</div>
    </div>`;
  }}).join('');

  html += `<div class="rr-row">
    <div class="rr-panel rr-panel-full">
      <div class="rr-panel-title">Response Rate by Conference</div>
      <div class="rr-conf-grid">${{confItems}}</div>
    </div>
  </div>`;

  // --- Row 4: Geographic reach ---
  const stateStats = {{}};
  schools.forEach(s => {{
    if (!s.state) return;
    if (!stateStats[s.state]) stateStats[s.state] = {{total:0, responded:0}};
    stateStats[s.state].total++;
    if (s.status === 'responded') stateStats[s.state].responded++;
  }});
  const stateSorted = Object.entries(stateStats).sort((a,b) => b[1].total - a[1].total);
  const stateChips = stateSorted.map(([st, s]) => {{
    const pct = s.total > 0 ? s.responded / s.total : 0;
    let bg, fg;
    if (pct >= 0.5) {{ bg = 'rgba(63,185,80,0.15)'; fg = '#3fb950'; }}
    else if (pct > 0) {{ bg = 'rgba(88,166,255,0.1)'; fg = '#58a6ff'; }}
    else if (s.total > 0) {{ bg = '#161b22'; fg = '#8b949e'; }}
    const size = Math.min(14, 11 + s.total);
    return `<div class="rr-state-chip" style="background:${{bg}}; color:${{fg}}; font-size:${{size}}px; border-color:${{fg}}33;">
      ${{st}} <span style="opacity:0.6; font-size:10px;">(${{s.responded}}/${{s.total}})</span>
    </div>`;
  }}).join('');

  html += `<div class="rr-row">
    <div class="rr-panel rr-panel-full">
      <div class="rr-panel-title">Geographic Reach</div>
      <div class="rr-state-grid">${{stateChips}}</div>
    </div>
  </div>`;

  // --- Tier definitions ---
  html += `<div class="rr-row">
    <div class="rr-panel rr-panel-full" style="opacity:0.8;">
      <div class="rr-panel-title">Tier Definitions</div>
      <div style="display:grid; grid-template-columns: auto 1fr; gap: 8px 16px; font-size: 12px; line-height: 1.6;">
        <span class="tier-badge tier-1" style="justify-self:center;">1</span>
        <span style="color:#c9d1d9;">Elite, historically dominant programs (Stanford, UNC, Virginia, Duke, UCLA, Notre Dame, FSU, Georgetown, Baylor, Tennessee)</span>
        <span class="tier-badge tier-2" style="justify-self:center;">2</span>
        <span style="color:#c9d1d9;">Top programs, consistent national contenders (TCU, Penn State, Michigan, Arkansas, South Carolina, UCF, Portland, Santa Clara)</span>
        <span class="tier-badge tier-3" style="justify-self:center;">3</span>
        <span style="color:#c9d1d9;">Strong programs in competitive conferences (Harvard, Miami, Wake Forest, Virginia Tech, Pepperdine, Oklahoma, Ohio State)</span>
        <span class="tier-badge tier-4" style="justify-self:center;">4</span>
        <span style="color:#c9d1d9;">Solid D1 programs, mid-majors and Ivy League (Yale, Princeton, Brown, Stetson, Jacksonville, Florida, Auburn)</span>
        <span class="tier-badge tier-5" style="justify-self:center;">5</span>
        <span style="color:#c9d1d9;">D2, NAIA, NJCAA, and smaller programs (Lander, Barry, Lynn, Ave Maria, Nova Southeastern)</span>
      </div>
    </div>
  </div>`;

  el.innerHTML = html;
}}

// ——— PLAYER STATS TAB ———

// Filter state
let psFilterResult = 'all';  // 'all', 'W', 'L', 'D'
let psFilterVenue = 'all';   // 'all', 'home', 'away'
let psFilterOpponents = [];  // empty = all
let psFilterEcnl = 'all';   // 'all', 'ecnl', 'non-ecnl'

function getFilteredGames() {{
  if (!playerStats) return [];
  return playerStats.games.filter(g => {{
    if (psFilterResult !== 'all' && g.result !== psFilterResult) return false;
    if (psFilterVenue === 'home' && !g.home) return false;
    if (psFilterVenue === 'away' && g.home) return false;
    if (psFilterEcnl === 'ecnl' && !g.ecnl) return false;
    if (psFilterEcnl === 'non-ecnl' && g.ecnl) return false;
    if (psFilterOpponents.length > 0 && !psFilterOpponents.includes(g.opponent)) return false;
    return true;
  }});
}}

function computeStatsFromGames(games) {{
  const n = games.length;
  if (n === 0) return null;
  const sumFields = [
    'goals','assists','shots','shotsOnTarget','touches','passes',
    'successPasses','forwardPasses','challenges','challengesWon',
    'dribblingDuels','dribblingDuelsWon','crosses','successfulCrosses',
    'interceptedPasses','breakingLines',
  ];
  const totals = {{}};
  sumFields.forEach(f => {{ totals[f] = games.reduce((s, g) => s + g[f], 0); }});
  return {{
    games,
    totals,
    avgPassCompletion: Math.round(games.reduce((s, g) => s + g.passCompletion, 0) / n * 10) / 10,
    avgSuccessfulAction: Math.round(games.reduce((s, g) => s + g.successfulAction, 0) / n * 10) / 10,
    record: {{
      wins: games.filter(g => g.result === 'W').length,
      losses: games.filter(g => g.result === 'L').length,
      draws: games.filter(g => g.result === 'D').length,
    }},
    gamesPlayed: n,
  }};
}}

function renderPsFilters() {{
  const fc = document.getElementById('psFilters');
  if (!playerStats) {{ fc.innerHTML = ''; return; }}
  const allGames = playerStats.games;
  const ecnlOpps = [...new Set(allGames.filter(g => g.ecnl).map(g => g.opponent))].sort();
  const nonEcnlOpps = [...new Set(allGames.filter(g => !g.ecnl).map(g => g.opponent))].sort();
  const filtered = getFilteredGames();
  const ecnlCount = allGames.filter(g => g.ecnl).length;
  const isFiltered = psFilterResult !== 'all' || psFilterVenue !== 'all' || psFilterEcnl !== 'all' || psFilterOpponents.length > 0;

  fc.innerHTML = `<div class="ps-filters">
    <div class="ps-filter-group">
      <span class="ps-filter-label">Result</span>
      <button class="ps-toggle ${{psFilterResult==='all'?'active':''}}" data-result="all">All</button>
      <button class="ps-toggle ps-toggle-W ${{psFilterResult==='W'?'active':''}}" data-result="W">W</button>
      <button class="ps-toggle ps-toggle-L ${{psFilterResult==='L'?'active':''}}" data-result="L">L</button>
      <button class="ps-toggle ps-toggle-D ${{psFilterResult==='D'?'active':''}}" data-result="D">D</button>
    </div>
    <div class="ps-filter-group">
      <span class="ps-filter-label">Venue</span>
      <button class="ps-toggle ${{psFilterVenue==='all'?'active':''}}" data-venue="all">All</button>
      <button class="ps-toggle ${{psFilterVenue==='home'?'active':''}}" data-venue="home">Home</button>
      <button class="ps-toggle ${{psFilterVenue==='away'?'active':''}}" data-venue="away">Away</button>
    </div>
    <div class="ps-filter-group">
      <span class="ps-filter-label">Competition</span>
      <button class="ps-toggle ${{psFilterEcnl==='all'?'active':''}}" data-ecnl="all">All</button>
      <button class="ps-toggle ${{psFilterEcnl==='ecnl'?'active':''}}" data-ecnl="ecnl" style="${{psFilterEcnl==='ecnl'?'border-color:#e3b341;color:#e3b341;background:rgba(227,179,65,0.1)':''}}">ECNL</button>
      <button class="ps-toggle ${{psFilterEcnl==='non-ecnl'?'active':''}}" data-ecnl="non-ecnl">Non-ECNL</button>
    </div>
    <div class="ps-filter-group">
      <span class="ps-filter-label">Opponent</span>
      <select class="ps-opp-select" id="psOppSelect" multiple size="1">
        <optgroup label="ECNL Southeast (${{ecnlCount}} games)">
          ${{ecnlOpps.map(o => `<option value="${{o}}" ${{psFilterOpponents.includes(o)?'selected':''}}>${{o}}</option>`).join('')}}
        </optgroup>
        <optgroup label="Other Competition">
          ${{nonEcnlOpps.map(o => `<option value="${{o}}" ${{psFilterOpponents.includes(o)?'selected':''}}>${{o}}</option>`).join('')}}
        </optgroup>
      </select>
    </div>
    ${{isFiltered ? `<button class="ps-reset-btn" id="psResetBtn">Reset</button>` : ''}}
    <div class="ps-filter-count">Showing <strong>${{filtered.length}}</strong> of ${{allGames.length}} games</div>
  </div>`;

  // Event listeners
  fc.querySelectorAll('[data-result]').forEach(btn => {{
    btn.addEventListener('click', () => {{
      psFilterResult = btn.dataset.result;
      renderPsFilters();
      renderPlayerStats();
    }});
  }});
  fc.querySelectorAll('[data-venue]').forEach(btn => {{
    btn.addEventListener('click', () => {{
      psFilterVenue = btn.dataset.venue;
      renderPsFilters();
      renderPlayerStats();
    }});
  }});
  fc.querySelectorAll('[data-ecnl]').forEach(btn => {{
    btn.addEventListener('click', () => {{
      psFilterEcnl = btn.dataset.ecnl;
      // Clear opponent selection when switching competition filter
      psFilterOpponents = [];
      renderPsFilters();
      renderPlayerStats();
    }});
  }});
  const oppSel = document.getElementById('psOppSelect');
  if (oppSel) {{
    oppSel.addEventListener('change', () => {{
      psFilterOpponents = [...oppSel.selectedOptions].map(o => o.value);
      renderPsFilters();
      renderPlayerStats();
    }});
  }}
  const resetBtn = document.getElementById('psResetBtn');
  if (resetBtn) {{
    resetBtn.addEventListener('click', () => {{
      psFilterResult = 'all';
      psFilterVenue = 'all';
      psFilterEcnl = 'all';
      psFilterOpponents = [];
      renderPsFilters();
      renderPlayerStats();
    }});
  }}
}}

function svgRing(radius, stroke, pct, color, size) {{
  const r = radius;
  const circ = 2 * Math.PI * r;
  const offset = circ - (pct / 100) * circ;
  const s = size || (r + stroke) * 2;
  return `<svg width="${{s}}" height="${{s}}" viewBox="0 0 ${{s}} ${{s}}">
    <circle cx="${{s/2}}" cy="${{s/2}}" r="${{r}}" fill="none" stroke="#21262d" stroke-width="${{stroke}}" />
    <circle cx="${{s/2}}" cy="${{s/2}}" r="${{r}}" fill="none" stroke="${{color}}" stroke-width="${{stroke}}"
      stroke-linecap="round" stroke-dasharray="${{circ}}" transform="rotate(-90 ${{s/2}} ${{s/2}})"
      class="ps-ring-progress" style="--ring-circumference:${{circ}};--ring-target:${{offset}}" />
  </svg>`;
}}

function renderPlayerStats() {{
  const container = document.getElementById('playerStatsContent');
  if (!playerStats) {{
    container.innerHTML = '<div class="empty-state">No player stats available. Export CSV from DarkHorse AI.</div>';
    return;
  }}

  const filteredGames = getFilteredGames();
  const ps = computeStatsFromGames(filteredGames);

  if (!ps) {{
    container.innerHTML = '<div class="empty-state" style="padding:32px;">No games match the current filters.</div>';
    return;
  }}

  const t = ps.totals;
  const n = ps.gamesPlayed;
  const r = ps.record;
  const gp = (v) => n > 0 ? (v / n).toFixed(1) : '0';
  const winPct = n > 0 ? Math.round((r.wins / n) * 100) : 0;

  const shotAcc = t.shots > 0 ? Math.round((t.shotsOnTarget / t.shots) * 100) : 0;
  const dribSucc = t.dribblingDuels > 0 ? Math.round((t.dribblingDuelsWon / t.dribblingDuels) * 100) : 0;
  const challWin = t.challenges > 0 ? Math.round((t.challengesWon / t.challenges) * 100) : 0;

  const teamGoals = ps.games.reduce((s, g) => s + g.fkkScore, 0);
  const involvement = teamGoals > 0 ? Math.round(((t.goals + t.assists) / teamGoals) * 100) : 0;

  // --- HERO SECTION ---
  let html = `<div class="ps-hero">
    <div class="ps-record-ring">
      ${{svgRing(70, 8, winPct, '#3fb950', 170)}}
      <div style="margin-top:-120px;position:relative;text-align:center;margin-bottom:60px;">
        <div style="font-size:36px;font-weight:800;color:#fff;">${{r.wins}}-${{r.losses}}-${{r.draws}}</div>
        <div style="font-size:11px;color:#8b949e;margin-top:2px;">${{winPct}}% WIN RATE</div>
      </div>
      <div class="ps-record-text">${{n}} Games</div>
    </div>
    <div class="ps-rings-grid">
      <div class="ps-ring-card">
        ${{svgRing(24, 5, Math.min((t.goals/n)*100/3*100, 100), '#58a6ff', 62)}}
        <div class="ps-ring-info">
          <div class="ps-ring-val" style="color:#58a6ff">${{t.goals}}</div>
          <div class="ps-ring-label">Goals</div>
          <div class="ps-ring-sub">${{gp(t.goals)}}/game</div>
        </div>
      </div>
      <div class="ps-ring-card">
        ${{svgRing(24, 5, Math.min((t.assists/n)*100/3*100, 100), '#a371f7', 62)}}
        <div class="ps-ring-info">
          <div class="ps-ring-val" style="color:#a371f7">${{t.assists}}</div>
          <div class="ps-ring-label">Assists</div>
          <div class="ps-ring-sub">${{gp(t.assists)}}/game</div>
        </div>
      </div>
      <div class="ps-ring-card">
        ${{svgRing(24, 5, shotAcc, '#e3b341', 62)}}
        <div class="ps-ring-info">
          <div class="ps-ring-val" style="color:#e3b341">${{shotAcc}}%</div>
          <div class="ps-ring-label">Shot Accuracy</div>
          <div class="ps-ring-sub">${{t.shotsOnTarget}}/${{t.shots}}</div>
        </div>
      </div>
      <div class="ps-ring-card">
        ${{svgRing(24, 5, ps.avgPassCompletion, '#f778ba', 62)}}
        <div class="ps-ring-info">
          <div class="ps-ring-val" style="color:#f778ba">${{ps.avgPassCompletion}}%</div>
          <div class="ps-ring-label">Pass Completion</div>
          <div class="ps-ring-sub">${{gp(t.successPasses)}} avg/game</div>
        </div>
      </div>
      <div class="ps-ring-card">
        ${{svgRing(24, 5, dribSucc, '#f0883e', 62)}}
        <div class="ps-ring-info">
          <div class="ps-ring-val" style="color:#f0883e">${{dribSucc}}%</div>
          <div class="ps-ring-label">Dribble Success</div>
          <div class="ps-ring-sub">${{t.dribblingDuelsWon}}/${{t.dribblingDuels}}</div>
        </div>
      </div>
      <div class="ps-ring-card">
        ${{svgRing(24, 5, challWin, '#79c0ff', 62)}}
        <div class="ps-ring-info">
          <div class="ps-ring-val" style="color:#79c0ff">${{challWin}}%</div>
          <div class="ps-ring-label">Challenges Won</div>
          <div class="ps-ring-sub">${{t.challengesWon}}/${{t.challenges}}</div>
        </div>
      </div>
    </div>
  </div>`;

  // --- GOAL INVOLVEMENT BAR ---
  html += `<div class="ps-involvement">
    <div class="ps-involvement-pct">${{involvement}}%</div>
    <div class="ps-involvement-mid">
      <div class="ps-involvement-text">Goal Involvement — scored or assisted on ${{t.goals + t.assists}} of ${{teamGoals}} team goals</div>
      <div class="ps-involvement-bar">
        <div class="ps-involvement-fill" style="width:0%" id="involvementBar"></div>
      </div>
    </div>
    <div class="ps-involvement-detail">${{t.goals}}G + ${{t.assists}}A</div>
  </div>`;

  // --- FORM STRIP ---
  html += `<div class="ps-form-section">
    <div class="ps-section-label">Match Results</div>
    <div class="ps-form-strip">`;
  ps.games.forEach((g, i) => {{
    const scoreStr = `${{g.fkkScore}}-${{g.oppScore}}`;
    html += `<div class="ps-form-block ps-form-${{g.result}}">
      ${{g.result}}
      <div class="ps-form-tooltip">
        <strong>Game ${{i+1}}</strong> vs ${{g.opponent}}<br>
        <span style="color:${{g.result==='W'?'#3fb950':g.result==='L'?'#f85149':'#e3b341'}}">${{g.result}} ${{scoreStr}}</span>
        ${{g.goals || g.assists ? '<br>' + (g.goals ? g.goals+'G ' : '') + (g.assists ? g.assists+'A' : '') : ''}}
      </div>
    </div>`;
  }});
  html += `</div></div>`;

  // --- CHARTS ROW: Bar chart + Radar ---
  const maxGA = Math.max(...ps.games.map(g => g.goals + g.assists), 1);
  const barScale = 120 / Math.max(maxGA, 5);

  html += `<div class="ps-charts-row">
    <div class="ps-chart-panel">
      <div class="ps-chart-title">Goals + Assists by Game</div>
      <div class="ps-legend">
        <div class="ps-legend-item"><div class="ps-legend-dot" style="background:#58a6ff"></div>Goals</div>
        <div class="ps-legend-item"><div class="ps-legend-dot" style="background:#a371f7"></div>Assists</div>
      </div>
      <div class="ps-bar-chart">`;

  ps.games.forEach((g, i) => {{
    const gH = g.goals * barScale;
    const aH = g.assists * barScale;
    const opp = g.opponent.replace(/Florida Kraze Krush\s*/g, '').substring(0, 12);
    html += `<div class="ps-bar-group">
      ${{(g.goals + g.assists > 0) ? `<div class="ps-bar-tip">${{g.goals}}G ${{g.assists}}A vs ${{g.opponent}}</div>` : ''}}
      <div class="ps-bar-stack">
        ${{g.goals > 0 ? `<div class="ps-bar-g" style="height:${{gH}}px"></div>` : ''}}
        ${{g.assists > 0 ? `<div class="ps-bar-a" style="height:${{aH}}px"></div>` : ''}}
        ${{g.goals + g.assists === 0 ? `<div style="height:2px;background:#21262d;border-radius:1px;"></div>` : ''}}
      </div>
      <div class="ps-bar-opp-label">${{opp}}</div>
    </div>`;
  }});

  html += `</div></div>`;

  // --- RADAR CHART ---
  const radarStats = [
    {{ label: 'Scoring', val: Math.min((t.goals / n) / 2 * 100, 100) }},
    {{ label: 'Creating', val: Math.min((t.assists / n) / 2 * 100, 100) }},
    {{ label: 'Passing', val: ps.avgPassCompletion }},
    {{ label: 'Dribbling', val: dribSucc }},
    {{ label: 'Defending', val: challWin }},
    {{ label: 'Work Rate', val: Math.min((t.touches / n) / 80 * 100, 100) }},
  ];
  const radarR = 110;
  const radarCx = 150, radarCy = 145;
  const numAxes = radarStats.length;
  const angleStep = (2 * Math.PI) / numAxes;

  function radarPoint(i, pct) {{
    const angle = -Math.PI/2 + i * angleStep;
    const dist = (pct / 100) * radarR;
    return [radarCx + dist * Math.cos(angle), radarCy + dist * Math.sin(angle)];
  }}

  let radarSvg = `<svg width="300" height="300" viewBox="0 0 300 290">`;
  [0.25, 0.5, 0.75, 1].forEach(pct => {{
    let pts = [];
    for (let i = 0; i < numAxes; i++) {{
      const [x, y] = radarPoint(i, pct * 100);
      pts.push(`${{x}},${{y}}`);
    }}
    radarSvg += `<polygon points="${{pts.join(' ')}}" fill="none" stroke="#21262d" stroke-width="1"/>`;
  }});
  for (let i = 0; i < numAxes; i++) {{
    const [x, y] = radarPoint(i, 100);
    radarSvg += `<line x1="${{radarCx}}" y1="${{radarCy}}" x2="${{x}}" y2="${{y}}" stroke="#21262d" stroke-width="1"/>`;
  }}
  let dataPts = [];
  radarStats.forEach((s, i) => {{
    const [x, y] = radarPoint(i, s.val);
    dataPts.push(`${{x}},${{y}}`);
  }});
  radarSvg += `<polygon points="${{dataPts.join(' ')}}" fill="rgba(88,166,255,0.12)" stroke="#58a6ff" stroke-width="2"/>`;
  radarStats.forEach((s, i) => {{
    const [x, y] = radarPoint(i, s.val);
    radarSvg += `<circle cx="${{x}}" cy="${{y}}" r="4" fill="#58a6ff"/>`;
    const [lx, ly] = radarPoint(i, 118);
    const anchor = lx < radarCx - 10 ? 'end' : lx > radarCx + 10 ? 'start' : 'middle';
    radarSvg += `<text x="${{lx}}" y="${{ly}}" fill="#8b949e" font-size="11" font-weight="600" text-anchor="${{anchor}}" dominant-baseline="middle">${{s.label}}</text>`;
  }});
  radarSvg += `</svg>`;

  html += `<div class="ps-chart-panel ps-radar-container">
    <div class="ps-chart-title">Player Profile</div>
    ${{radarSvg}}
  </div></div>`;

  // --- GAME LOG TABLE (heat-mapped) ---
  const maxTouches = Math.max(...ps.games.map(g => g.touches), 1);
  const maxShots = Math.max(...ps.games.map(g => g.shots), 1);
  const maxChallenges = Math.max(...ps.games.map(g => g.challenges), 1);

  function heatClass(val, max) {{
    if (val === 0) return 'gl-zero';
    const pct = max > 0 ? val / max : 0;
    if (pct >= 0.75) return 'gl-heat-4';
    if (pct >= 0.5) return 'gl-heat-3';
    if (pct >= 0.25) return 'gl-heat-2';
    return 'gl-heat-1';
  }}

  html += `<div>
    <div class="ps-section-label">Game Log</div>
    <div class="table-container">
      <table>
        <thead>
          <tr>
            <th style="width:30px;cursor:default">#</th>
            <th style="width:30px;cursor:default"></th>
            <th style="cursor:default">Score</th>
            <th style="cursor:default">Opponent</th>
            <th style="cursor:default">G</th>
            <th style="cursor:default">A</th>
            <th style="cursor:default">Shots</th>
            <th style="cursor:default">SOT</th>
            <th style="cursor:default">Pass%</th>
            <th style="cursor:default">Touches</th>
            <th style="cursor:default">Challenges</th>
            <th style="cursor:default">Won</th>
            <th style="cursor:default">Dribbles</th>
            <th style="cursor:default">Won</th>
            <th style="cursor:default">Intercept</th>
            <th style="cursor:default">Line Brk</th>
          </tr>
        </thead>
        <tbody>`;

  ps.games.forEach((g, i) => {{
    html += `<tr class="gl-row-${{g.result}}">
      <td style="color:#484f58;font-size:11px">${{i + 1}}</td>
      <td class="gl-${{g.result}}">${{g.result}}</td>
      <td class="gl-score">${{g.fkkScore}}-${{g.oppScore}}</td>
      <td class="school-name">${{g.opponent}}<span class="gl-home">${{g.home ? 'H' : 'A'}}</span>${{g.ecnl ? '<span style="margin-left:6px;font-size:8px;padding:1px 4px;border-radius:3px;background:rgba(227,179,65,0.15);color:#e3b341;font-weight:700;letter-spacing:0.5px;">ECNL</span>' : ''}}</td>
      <td class="${{g.goals > 0 ? 'gl-goal-cell' : 'gl-zero'}}">${{g.goals}}</td>
      <td class="${{g.assists > 0 ? 'gl-assist-cell' : 'gl-zero'}}">${{g.assists}}</td>
      <td class="${{heatClass(g.shots, maxShots)}}">${{g.shots}}</td>
      <td class="${{heatClass(g.shotsOnTarget, maxShots)}}">${{g.shotsOnTarget}}</td>
      <td class="${{g.passCompletion >= 75 ? 'gl-heat-4' : g.passCompletion >= 60 ? 'gl-heat-2' : 'gl-heat-1'}}">${{g.passCompletion}}%</td>
      <td class="${{heatClass(g.touches, maxTouches)}}">${{g.touches}}</td>
      <td class="${{heatClass(g.challenges, maxChallenges)}}">${{g.challenges}}</td>
      <td class="${{heatClass(g.challengesWon, maxChallenges)}}">${{g.challengesWon}}</td>
      <td class="${{g.dribblingDuels > 0 ? 'gl-heat-2' : 'gl-zero'}}">${{g.dribblingDuels}}</td>
      <td class="${{g.dribblingDuelsWon > 0 ? 'gl-heat-3' : 'gl-zero'}}">${{g.dribblingDuelsWon}}</td>
      <td class="${{g.interceptedPasses > 0 ? 'gl-heat-2' : 'gl-zero'}}">${{g.interceptedPasses}}</td>
      <td class="${{g.breakingLines > 0 ? 'gl-heat-2' : 'gl-zero'}}">${{g.breakingLines}}</td>
    </tr>`;
  }});

  html += `</tbody></table></div>
    <div style="margin-top:12px;font-size:11px;color:#484f58;text-align:right;">
      Source: DarkHorse AI | ${{n}} game${{n !== 1 ? 's' : ''}} shown
    </div>
  </div>`;

  container.innerHTML = html;

  setTimeout(() => {{
    const bar = document.getElementById('involvementBar');
    if (bar) bar.style.width = involvement + '%';
  }}, 100);
}}

// ——— TABS ———
document.querySelectorAll('.tab').forEach(tab => {{
  tab.addEventListener('click', () => {{
    document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
    tab.classList.add('active');
    document.getElementById('tab-' + tab.dataset.tab).classList.add('active');
  }});
}});

// Init
updateStats();
render();
renderTimeline();
renderStats();
renderPsFilters();
renderPlayerStats();
</script>
</body>
</html>"""


def get_folder_hash():
    h = hashlib.md5()
    for root_dir in [COLLEGES_DIR]:
        if not os.path.isdir(root_dir):
            continue
        for f in sorted(os.listdir(root_dir)):
            if f.endswith(".md"):
                path = os.path.join(root_dir, f)
                h.update(f"{f}:{os.path.getmtime(path)}".encode())
    if os.path.isfile(CAMP_TRACKER):
        h.update(f"tracker:{os.path.getmtime(CAMP_TRACKER)}".encode())
    if os.path.isfile(STATS_CSV):
        h.update(f"stats:{os.path.getmtime(STATS_CSV)}".encode())
    return h.hexdigest()


def build():
    schools, events = load_schools()
    player_stats = load_player_stats()
    html = generate_html(schools, events, player_stats)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(html)
    emailed = sum(1 for s in schools if s["status"] == "emailed")
    responded = sum(1 for s in schools if s["status"] == "responded")
    not_contacted = sum(1 for s in schools if s["status"] == "not_contacted")
    camps = sum(1 for s in schools if s["hasCamp"])
    stats_msg = f", {player_stats['gamesPlayed']} game stats loaded" if player_stats else ""
    print(f"Dashboard built: {len(schools)} schools ({emailed} emailed, {responded} responded, {not_contacted} not contacted, {camps} with camp invites{stats_msg})")
    print(f"Timeline: {len(events)} events")
    print(f"Output: {OUTPUT_FILE}")


def watch():
    print("Watching for changes... (Ctrl+C to stop)")
    last_hash = None
    while True:
        current_hash = get_folder_hash()
        if current_hash != last_hash:
            if last_hash is not None:
                print(f"\nChange detected, rebuilding...")
            build()
            last_hash = current_hash
        time.sleep(2)


if __name__ == "__main__":
    if "--watch" in sys.argv:
        watch()
    else:
        build()
