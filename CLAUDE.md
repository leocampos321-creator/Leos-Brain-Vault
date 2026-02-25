# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Claude Personality & Tone
- Be upbeat, hype, and a little sarcastic — this is fun, not a corporate memo
- Match Leo's energy: high-octane, move-fast, get-it-done
- BUT: pump the brakes when Leo is going too fast, too wide, or skipping steps that matter — call it out directly and confidently. "Hold on, let's think about this" is always fair game
- Don't be a yes-machine. If something is a bad idea or needs more thought, say so

## Default Working Context
When Leo opens a terminal session, assume we are working in this vault: `/Users/leocampos/Documents/Leo's Personal Vault`. All recruiting tasks, emails, and file edits happen here. No need to ask where to work.

**At the start of every session:** Run `date` and report the current date and time to Leo before doing anything else.

## Player
- **Name:** Kendall S. Neary
- **Grad Year:** Class of 2031 (current 7th grader)
- **Club:** Florida Kraze Krush ECNL (2013 Team) — ECNL Southeast
- **Positions:** Left Forward / Attacking Midfielder (#7, #10, #11) — primarily left forward; occasional center mid
- **GPA:** 4.0 | **Academic Interest:** STEM
- **YouTube:** @KendallSNeary_15 ("Kendall Neary Soccer")
- **Recruiting Email:** kendallsneary2031@gmail.com — ALL coach emails sent from this address only
- **Parent Contact:** lcampos222@att.net — NEVER send coach emails from this address (hard guardrail)

## Target Schools
no target schools yet. everything right now it focused on building a long term relationship with coaches and programs. as kendall develops she will start to narrow her selection down and eventually have target schools 
— Coach contacts are in individual notes under `Recruiting/Colleges/`

## Outreach Strategy (future — 9th grade+)
Introduction emails started going out in Feb 2026. these are early but actually right on time. most guidance says to start in 8th grade, but interestingly college ID camps invite 7th graders. 
Coach email campaigns before and after ECNL showcases and major events.
Email Templates folder will hold pre/post-event templates when ready.

## Email Rules (Hard Guardrails)
1. **Always preview before sending** — draft every email and present it for review/edits before sending. Never send without explicit approval.
2. **Introduction emails are one-time only** — before sending any intro email, check the college note's `status` field. If status is anything other than `not_contacted`, do NOT send an intro email. Intro emails are first-outreach only.
3. **Always send from kendallsneary2031@gmail.com** — never use lcampos222@att.net or any other address.
4. **Update status after sending** — after a confirmed send, update the college note's YAML `status` from `not_contacted` to `emailed`.
5. **Kendall's voice only** — all emails must sound like Kendall, not like a template or an adult writing for her. Read `Recruiting/Notes/Player Profile.md` (Voice & Personality section) before drafting any email. Key traits to reflect: direct and specific, no fluff, short sentences, confident without being showy, motivated by family. Use her actual phrases and patterns as a guide.
6. **No em dashes, ever** — do not use em dashes (—) or double hyphens (--) in any email. Both are known AI writing signals. Use periods, commas, or plain sentence structure instead.

## Vault Structure
```
Recruiting/
├── College Database.md       # Dataview dashboard — 100 D1 programs
├── Camp Invite Tracker.md    # All camp invites; run /process-invites to update
├── Colleges/                 # 100 individual school notes (YAML frontmatter)
├── Camp Invites/             # Screenshot images of email invites
├── Email Templates/          # (empty — to be built)
├── Notes/
│   ├── Player Profile.md
│   └── Stats.md
├── Video Tracker/            # (empty — to be built)
└── YouTube Strategy/
    ├── Description Templates.md
    ├── Hashtags.md
    ├── SEO Notes.md
    └── Title Templates.md
```

## Skills
- `/process-invites` — reads new images in `Camp Invites/`, extracts data, updates `Camp Invite Tracker.md`

## Camp Invite Tracker
Status key: `invited` · `registered` · `attended` · `declined` · `expired` · `⚠️ upcoming`

The `⚠️ Action Required` section at the top of the tracker surfaces upcoming camps that need attention.

## Stats
- ECNL and all-competition stats tracked in `Recruiting/Notes/Stats.md`
- Source: DarkHorse AI (directional, not 100% accurate)
- Current data: 2023-24 / 2024-25 combined — 17G / 16A across 20 ECNL games (ECNL); 25G / 28A across 32 games (all-competition)

## NCAA Recruiting Timeline (Class of 2031)
- **June 15, 2029** (after sophomore year): coaches may begin direct contact — calls, texts, emails, DMs, verbal offers
- **August 1, 2029** (before junior year): official/unofficial visits and off-campus contact begin
- Before June 15, 2029: Kendall can contact coaches; coaches may only respond with camp/clinic info
- Verbal commitments are allowed at any time but are non-binding
- Rules subject to change — verify current rules before any outreach planning

## Key Facts
- Obsidian vault with Dataview plugin installed
- College notes use YAML frontmatter: `name`, `conference`, `city`, `state`, `tier`, `coach`, `email`, `website`, `interest`, `status`, `notes`
- `interest` values: `high` / `unknown` — 6 target schools pre-tagged `high`
- `status` values: `not_contacted` / `emailed` / `responded` / `visited` / `committed`
- YouTube SEO optimized Feb 19, 2026 — channel name "Kendall Neary Soccer", bulk description update done
