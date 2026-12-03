# Presenting guide — Inlet (Arpit Singh, Aryan Sharma & Amiya Kumar)

## What's here
- `Inlet_Deck.html` — the presentation website: one file, works offline, fonts and screenshots built in. **Present from this one.**
- `Inlet_Deck.pptx` — the same 12 slides for PowerPoint / Keynote (Morph transitions, self-building slides, speaker notes). Use it for submission or as a backup.
- `Fonts/` — Manrope (Regular, Medium, SemiBold, Bold). Already installed on Arpit's Mac. On any other computer, install all four files (double-click → Install) **before** opening the .pptx. The HTML deck doesn't need them — the font is built into it.
- The same deck is also online at **https://inlet-pdm0.onrender.com/deck** (the app itself: https://inlet-pdm0.onrender.com).

## The look
White pages, Manrope, black headlines, dark rounded cards with lime numbers, one blue accent — a clean, minimal pitch-deck style.

## The idea
One blue **row** is the clean data (lime when it sits on a dark card). It starts as the cursor on the title, becomes the messy ₹ cell, the project we picked, the engine, the column match, the COMMIT, the live badge, and ends as the full stop after "Thank you". Everything else builds by itself — one click per slide.

## HTML deck — keys
- **→ / Space / PageDown / clicker** next · **← / PageUp** back · **Home / End** first / last · **1–9, 0** jump to a slide
- **F** fullscreen · **N** presenter-notes window (timer + next slide; drag it to the laptop screen, put the deck on the projector — extend displays, don't mirror) · **Shift+N** notes at the bottom if pop-ups are blocked · **P** hides the progress bar for a clean stage

## Who says what (about 10 minutes, ~50 s a slide)
| # | Slide | Speaker |
|---|---|---|
| 1 | Messy files in. Clean MySQL out. | Arpit |
| 2 | The problem | Arpit |
| 3 | Why we chose it | Aryan |
| 4 | The idea — three steps | Arpit |
| 5 | Architecture | Aryan |
| 6 | Seven stages | Aryan |
| 7 | Type detection & column matching | Arpit |
| 8 | Never twice, always reversible | Amiya |
| 9 | Interface | Arpit |
| 10 | Real results (+ live demo if time) | Arpit |
| 11 | Tested, deployed, live | Amiya |
| 12 | What's next → Thank you | Amiya, then Arpit |

The full script for each slide is in the speaker notes (N in the HTML deck, Presenter View in PowerPoint).

**Areas each of you owns for questions**
- **Arpit** — home page, 3D hero, live-demo workbench, app interface and design tokens, interactive guides (tour, inspector), type detection (`profile.py`) and column matching (`contract.py`).
- **Aryan** — file reading (`extract.py`), cleaning rules (`clean.py`), MySQL schema and SQL (`schema.sql`, `sqlgen.py`), the seven stages and the architecture.
- **Amiya** — the transactional load, undo and quarantine (`runner.py`), inbox automation (`watcher.py`), tests and deployment (Render + Aiven).

## Live demo (if there's time after slide 10)
1. Open the live site a minute early — Render's free plan sleeps after 15 minutes and takes ~50 s to wake.
2. Home page → **Make it messy** → turn the dial to 10. The right side is the real engine.
3. **Open Inlet** → New pipeline → *Orders — week 1* → Create table → Load. Then load *week 2* (renamed columns are matched) and *week 3* (5 rows set aside). Undo week 3.

## Before class (5 minutes)
1. Open `Inlet_Deck.html` on the classroom computer, press F, click through slides 1–3.
2. If using the .pptx there, install the four Manrope fonts first, then check slide 1 shows a clean sans-serif (not Times or Arial).
3. Keep both files on a USB stick.

## Rebuilding
```bash
.venv/bin/python deck/tools/build_html.py inlet-pdm0.onrender.com
.venv/bin/python deck/tools/build_pptx.py inlet-pdm0.onrender.com
```
Screenshots come from a separate demo database (`deck/tools/story.py`), so real data is never touched.
