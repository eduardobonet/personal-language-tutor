---
name: sync-qmatrix
description: >-
  Use this skill whenever the user finishes Anki reviews, completes a worksheet,
  Duet recording, or checkpoint batch, or asks to sync Anki and update their
  Learnable Topic Tracker (road_to_B1/<lang>/qmatrix.xlsx) and curriculum index
  (road_to_B1/<lang>/index.docx) with the current date.
---

# Sync Anki & Update Learnable Topic Tracker (`road_to_B1/<lang>/qmatrix.xlsx`)

Use this workflow at the end of a study session (after Anki reviews, worksheet practice, checkpoints, or spoken Duet recordings) to pull fresh AnkiWeb telemetry, score newly completed items per learnable topic (KC), and safely update the **Learnable Topic Tracker** (`road_to_B1/<lang>/qmatrix.xlsx`) plus the qualitative curriculum summary (`road_to_B1/<lang>/index.docx`). Default `<lang>` to `nl` when unspecified.

## Steps

1. **Check Drive sync state & read current `qmatrix.xlsx` + `index.docx`**
   - Inspect local Google Drive sync timestamps for spreadsheets and `.docx` files:
     ```bash
     python3 scripts/sheet_tools.py check road_to_B1/<lang>
     python3 scripts/docx_tools.py check road_to_B1/<lang>
     ```
   - Read the current tracker workbook and capture its exact `mtime_ns` (printed on `stderr` in `[sync] ... mtime_ns=...`):
     ```bash
     python3 scripts/sheet_tools.py read road_to_B1/<lang>/qmatrix.xlsx --json
     ```
   - Read the running curriculum index and capture its `mtime_ns`:
     ```bash
     python3 scripts/docx_tools.py read road_to_B1/<lang>/index.docx
     ```
   - Check the latest timestamp row in the `Audit History` tab of `qmatrix.xlsx` to identify every worksheet, checkpoint, or Duet recording modified since the last audit.

2. **Sync AnkiWeb & pull live per-tag telemetry**
   - Trigger an AnkiWeb sync first (so AnkiDroid reviews are pulled into Anki Desktop) and inspect tag mastery and struggling cards in one command:
     ```bash
     python3 scripts/anki_sync.py --lang <lang> inspect --sync --by-tag --struggling
     ```
   - *(Note: Run sandboxed first; if localhost `127.0.0.1:8765` is blocked by the sandbox, retry with `BypassSandbox: true` using the identical `toolSummary`.)*
   - Record key tag deltas: lapses, struggling card count (`lapses >= 2`), average interval, new vs. mature counts, and the top struggling cards.

3. **Score newly completed items (Per-Topic Credit Assignment)**
   - For each modified worksheet or checkpoint, read it via `python3 scripts/docx_tools.py read <path>` (check `[sync]` `mtime` to confirm Drive finished syncing). For Duet recordings in `road_to_B1/<lang>/audio/inbox/`, **never call `read_file` directly on `.webm`** — run `python3 scripts/duet_drill.py prepare-audio --lang <lang>` first to remux `.webm` → `.ogg` and get durations, then listen to **one `.ogg`/`.m4a` at a time** via `read_file` (passing `AudioOptions` `StartTime: 0, EndTime: <duration_ms + 1000>` if > 5 min) and score 1st spoken attempts separately from shadow repeats (`Modality = Spoken`).
   - Score **only** items newly completed since the latest `Audit History` timestamp (never double-count earlier batches!).
   - Assign credit/penalties independently to each underlying learnable topic:
     - **`1st Pass` / `Opps`**: add exact integer deltas (`1st Pass %` is calculated by live spreadsheet formula `=IF(E{row}>0,D{row}/E{row},"")` + cached value).
     - **`TK Fixed` / `TK Opps` (2nd-Try recovery)**: count unassisted hint-based self-corrections only (do **not** count post-reveal fixes or Google-assisted lookups as unassisted recovery—log those in `TK Notes`).
     - **`? Flags`**: increment when Eduardo marks `?`; log unmarked Tier 1 errors as highest priority and `?`-marked passes as lucky guesses.
     - **Communication-first weighting**: keep Tier 1 `High` conversational topics prioritized above Tier 3 `Low (polish)`.
     - **Empirical topic splitting**: if performance diverges sharply across sub-contexts of a topic, call it out in `Recent / CP1` or split into a dedicated row when warranted.

4. **Update `road_to_B1/<lang>/qmatrix.xlsx` with conflict-safe write**
   - Build the updated JSON workbook spec (in scratch) with today's date (`YYYY-MM-DD`):
     - **Tab 1 (`Tier 1 - Active KCs`):**
       - Update every affected row (`1st Pass`, `Opps`, `Recent / CP1`, `TK Fixed`, `TK Opps`, `TK Notes`, `? Flags`, `Spoken (1st-Pass)`, `Anki Signal`, `Last Updated = YYYY-MM-DD`).
       - Keep Tier 1 `High` rows sorted weakest-first (ascending `1st Pass %`), keeping low-priority polish at the bottom before the two `TOTAL` summary rows.
       - Preserve live Excel/Google Sheets formulas (`IF(...)`, `SUM(...)`) AND update their cached `"v"` values.
     - **Tab 2 (`KC Trend (Matrix)` — wide `Topic × Date` chart-ready view):**
       - Append a new date column (e.g., `YYYY-MM-DD` or `YYYY-MM-DD (Spoken)`) referencing the new rows in `KC History (By Date)` via live formula `'KC History (By Date)'!K{row}` (with cached `"v"`), and update the final Delta formula column.
     - **Tab 3 (`KC History (By Date)` — tidy per-date × per-topic time-series log):**
       - Append one dated row per active topic (`Date`, `Timestamp`, `KC Code`, `Priority`, `Modality` [`Written` or `Spoken`], `Batch Pass`, `Batch Opps`, `Batch %`, `Cum Pass`, `Cum Opps`, `Cum %`, `Cum TK Fix`, `Cum TK Opps`, `Cum TK %`, `? Flags`, `Anki Signal`, `Source / Batch`) with live `%` formulas.
     - **Tab 4 (`Tier 2 - B1 Roadmap`):** Preserve planned next-stage topics (promote a row to Tab 1 only when actively introduced in lessons).
     - **Tab 5 (`Audit History`):** Append a new dated session-level snapshot row (`Timestamp = YYYY-MM-DD HH:MM`, `Batch / Scope Audited`, `Modality`, `Total Opps`, `Tier 1 High 1st %`, `All KCs 1st %`, `? Flags`, `AnkiWeb Synced`, `Top Bottleneck`, `Key Highlights`).
   - Write atomically with conflict protection using the `qmatrix.xlsx` `mtime_ns` captured in Step 1 (`sheet_tools.py write` automatically refreshes `road_to_B1/<lang>/tracker.json` for the PWA Tracker tab!):
     ```bash
     python3 scripts/sheet_tools.py write road_to_B1/<lang>/qmatrix.xlsx --if-unchanged <qmatrix_mtime_ns> --input <scratch_json>
     ```

5. **Sync qualitative summary in `road_to_B1/<lang>/index.docx` (if anything changed)**
   - Update the Lesson Log, Sub-Skill Mastery (`Status`, `Last Practiced`, `Notes & Focus` — never promote to mastered without a delayed, zero-hint checkpoint pass), the one-line latest audit summary pointing to `road_to_B1/<lang>/qmatrix.xlsx`, and the Watchlist (only when traps or sub-skill notes actually changed).
   - Write conflict-safely using the `index.docx` `mtime_ns` captured in Step 1:
     ```bash
     python3 scripts/docx_tools.py write road_to_B1/<lang>/index.docx --if-unchanged <index_mtime_ns> --input <scratch_md>
     ```

6. **Deliver a concise target-language wrap-up**
   - Reply in clear, encouraging target language (100% Dutch for `nl`, 100% Italian for `it`, etc.) with:
     1. **AnkiWeb sync & telemetry highlights** (synced timestamp, notable tag shifts, top struggling cards).
     2. **Learnable Topic Tracker highlights** (new total opportunities, Tier 1 High 1st-pass %, biggest wins, and the #1 structural focus point right now).
     3. **Concrete next step** (which micro-sprint, worksheet section, Duet bundle, or Anki tag to hit next) + clickable links to `road_to_B1/<lang>/qmatrix.xlsx` and `road_to_B1/<lang>/index.docx`.
