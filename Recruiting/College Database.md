# College Database

100 D1 women's soccer programs. Each school has its own note in `Recruiting/Colleges/` — open any school to add coach contacts, notes, and track outreach.

> **Requires Dataview plugin.** Install it free in Obsidian: Settings → Community plugins → Browse → search "Dataview" → Install → Enable.

---

## All High Interest Schools

```dataview
TABLE conference AS Conference, city + ", " + state AS Location, coach AS Coach, email AS Email, status AS Status
FROM "Recruiting/Colleges"
WHERE interest = "high"
SORT tier ASC, name ASC
```

---

## Schools Not Yet Contacted

```dataview
TABLE conference AS Conference, city + ", " + state AS Location, tier AS Tier, coach AS Coach, email AS Email
FROM "Recruiting/Colleges"
WHERE status = "not_contacted"
SORT tier ASC, name ASC
```

---

## Full Database — All 100 Schools

```dataview
TABLE conference AS Conference, city + ", " + state AS Location, tier AS Tier, interest AS Interest, status AS Status
FROM "Recruiting/Colleges"
SORT tier ASC, name ASC
```

---

## By Conference

```dataview
TABLE name AS School, city + ", " + state AS Location, tier AS Tier, interest AS Interest, status AS Status
FROM "Recruiting/Colleges"
SORT conference ASC, tier ASC
```

---

## Tier Reference

| Tier | Label | Description |
|------|-------|-------------|
| 1 | Elite | Perennial top 10 — UNC, Notre Dame, Stanford, UCLA, Florida State, Virginia, Duke, Tennessee, Georgetown, Baylor |
| 2 | Strong | Consistent top 25 — TCU, West Virginia, Texas A&M, Arkansas, Penn State, Portland, Michigan, etc. |
| 3 | Solid | Regular top 50 — includes all 6 of Kendall's current target schools |
| 4 | Target | Strong D1 programs worth tracking as recruiting develops |

---

## Status Values

| Status | Meaning |
|--------|---------|
| `not_contacted` | No outreach yet |
| `emailed` | Initial email sent |
| `responded` | Coach has replied |
| `visited` | Campus or official visit completed |
| `committed` | Committed |
