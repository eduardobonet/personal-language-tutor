---
name: process-lesson
description: >-
  Use this skill whenever a new lesson PDF/DOCX is added to road_to_B1/<lang>/
  (default lang: nl, e.g. road_to_B1/nl/ or road_to_B1/it/) or when the user
  asks to process a weekly lesson into .docx overview notes, practice
  exercises, live voice prompts, Anki cards, and optional spoken Duet drills.
---

# Process Weekly Language Lesson (`road_to_B1/<lang>/`)

Follow this workflow to turn a raw lesson PDF/DOCX into a clean lesson folder `road_to_B1/<lang>/lesXX/` (default `<lang>` = `nl` when unspecified) with structured `.docx` study materials (Google Drive only, no `.md` files inside `road_to_B1/`), synced Anki cards, and an optional hands-free spoken Duet drill.

## Steps

1. **Resolve `<lang>` & inspect existing state + telemetry**
   - Identify the target language code `<lang>` (`nl` by default, `it` for Italian, etc.) and verify `road_to_B1/<lang>/` and `road_to_B1/<lang>/lesXX/` for the new PDF/DOCX file (if it was dropped at the root of `road_to_B1/<lang>/`, move it into `road_to_B1/<lang>/lesXX/`).
   - Read the running curriculum index and **Learnable Topic Tracker** (`qmatrix.xlsx`):
     ```bash
     python3 scripts/docx_tools.py read road_to_B1/<lang>/index.docx
     python3 scripts/sheet_tools.py read road_to_B1/<lang>/qmatrix.xlsx -q
     ```
     to see the lesson number, previous sub-skill states, weakest Tier 1 topics in `qmatrix.xlsx`, and active recurring traps.
   - Read `road_to_B1/<lang>/anki/manifest.json` and `road_to_B1/<lang>/anki/config.json` to see existing card sets and the target deck.
   - If AnkiConnect is reachable, run:
     ```bash
     python3 scripts/anki_sync.py --lang <lang> inspect --by-tag --struggling
     ```
     Use weak tags and struggling cards to choose spiral-review items for the worksheet and live voice brief.

2. **Read the lesson PDF/DOCX thoroughly**
   - Use `read_file` on the PDF (review both OCR and rendered page images so formatted tables or typos are caught accurately) or `scripts/docx_tools.py read` if the tutor provided a `.docx`.
   - Gently correct any typos from the raw class notes in the structured overview.

3. **Create structured `.docx` lesson overview (no `.md` files)**
   - Pipe structured Markdown directly into `python3 scripts/docx_tools.py write road_to_B1/<lang>/lesXX/overzicht_YYYY-MM-DD.docx` containing:
     - Lesson metadata (number, date, language, topic)
     - Conversation highlights & useful expressions
     - Vocabulary table with target term, explanation/translation, and usage/gender notes
     - Grammar breakdown with concise rules, examples, exceptions, AND a compact 2–4 step decision checklist for each tricky contrast (these same cues become hint prompts during coaching)
     - Homework & next-lesson preview
   - Update `road_to_B1/<lang>/index.docx` via `scripts/docx_tools.py write road_to_B1/<lang>/index.docx --if-unchanged <mtime_ns>` (using the `mtime_ns` printed in Step 1 so a concurrent Google Drive sync is never clobbered):
     - Add the new lesson row to the Lesson Log.
     - Add the lesson's decision-level sub-skills to the mastery table.
     - Log any new recurring traps in the watchlist.

4. **Create weekly interactive practice worksheets (`worksheets/*.md` for PWA) & live voice brief (100% target language)**
   - **Default format — 5 independent sheets × 10 items** (not one 50-item sheet): create `road_to_B1/<lang>/worksheets/lesXX_<topic>_1.md` … `lesXX_<topic>_5.md` using the PWA interactive Markdown format (`AGENTS.md`):
     - Frontmatter (`id`, `title`, `lesson`, `theme` — short shared lesson/pack theme for PWA grouping, `type: worksheet`, `round: 1`, `status: open`, `feedback_delay`, `focus_kcs`).
     - Set `feedback_delay: 0` on `_1.md` when introducing a brand-new grammar point (so Round 1 hints arrive immediately before errors proceduralize), and `feedback_delay: 60` on follow-up sheets `_2.md`–`_5.md` (so Round 1 hints unlock after 1 hour for spaced Round 2 retrieval).
     - Interactive controls: `[[input:qN | placeholder="..."]]` for sentence writing, `[[textarea:qN | placeholder="..."]]` for explanations/free writing, `[[radio:qN]]` (`- ( ) ...`) for single-choice & ShadowBox, and `[[check:qN]]` (`- [ ] ...`) for multi-select checks. **Anti-spoiler placeholder rule:** `placeholder="..."` must ONLY be a generic UI label (e.g., `Typ je zin...`, `Typ het juiste woord...`, `Schrijf je uitleg...`, or omitted) — **never** put sentence starters, partial clauses, conjugated verbs, or connectors inside `placeholder="..."` (even on faded items 1–3; if light scaffolding is needed, give a non-spoiling cue in the prompt without pre-assembling the clause or word order).
     - Place the Answer Key inside a hidden `:::answer-key ... :::` block at the bottom (stripped automatically in the PWA, available for agent/Cloud Grader grading).
     - *(Optionally also generate a `.docx` copy under `lesXX/oefeningen/` if Eduardo specifically asks for a printable/Google Docs version.)*
   - **Write every worksheet in clear A2/B1 target language** (instructions, prompts, hints, and hidden Answer Key — no English instructions), with a one-line `?` confidence-flag tip at the top.
   - **Structure of each 10-item sheet (Worked → Faded → Interleaved):**
     1. **Worked → Faded (items 1–3):** 1 brief worked example (showing decision steps, unnumbered) followed by 2–3 lightly scaffolded items on the week's core grammar/vocab.
     2. **Focused Production (items 4–7):** Unscaffolded items on the lesson's target structures.
     3. **Mixed Interleaved Review (items 8–10, ~30% spiral review):** **No rule header and no tense/grammar labels!** Blindly mix items from earlier lessons, recurring traps, and weak Anki tags alongside the new structures.
   - **Standalone practices (separate `.md` files — NOT inside `_1`…`_5`):**
     - **ShadowBox Judgment Drill (`lesXX_kies_en_leg_uit.md`):** 4–6 realistic target-language mini-scenarios, each with 3 plausible responses (1 natural, 1 subtle grammar trap, 1 grammatically okay but unnatural/wrong nuance). Ask Eduardo to pick the best option (`[[radio:...]]`) **and write 1 target-language sentence explaining why** (`[[textarea:...]]`), with brief native rationales in `:::answer-key ... :::`.
     - **Short Free Writing (`lesXX_vrij_schrijven.md`, when helpful):** Realistic 4–6 sentence prompt with zero word bank or checklist (`[[textarea:...]]`).
   - Pipe a tailored **Live Voice Conversation Brief** (in the target language) directly into `python3 scripts/docx_tools.py write road_to_B1/<lang>/lesXX/live_voice_prompt.docx`, ready to copy-paste into Gemini Live / ChatGPT Voice. Include:
     - The week's grammar/vocab + 1–2 active watchlist/struggling-tag items.
     - Explicit coaching instructions: keep natural recasts for minor slips so conversation flows, **and** for the week's 2–3 focus patterns, pause briefly with a 1-shot light hint so Eduardo self-corrects rather than only hearing the answer.

5. **Create & validate Anki cards (`Dutch Multi-Context` or `Cloze`)**
   - Create `road_to_B1/<lang>/anki/lesXX_<topic>.csv`:
     - Prefer **`#notetype:Dutch Multi-Context`** (`#tags column:10`, columns `Item,Meaning,GrammarNote,S1..S6,Tags`) for core reusable verbs, chunks, and personal vocabulary—each item gets 4–6 short, low-cue rotating sentences (`sentence | translation | target-language note | categories`) with `[[answer::hint]]` blanks so FSRS tracks the **item** without phrase-memorization.
     - Use classic **`#notetype:Cloze`** (`#tags column:3`) for one-off contrastive drills or targeted worksheet error fixes.
   - Follow non-spoiling card-quality rules:
     - Natural, short, low-cue spoken sentences (avoid vivid giveaway nouns).
     - **Never spoil the target spelling, auxiliary choice, or grammar rule in the front hint**: use neutral paired hints for auxiliaries (`hebben / zijn`, `avere / essere`), plain meaning cues for verbs/vocab, and keep all explanations/category pills on the Back.
     - Quote any CSV field containing a comma.
     - Tag with `lesX` plus consistent lowercase/hierarchical tags so `anki_sync.py --lang <lang> inspect --by-tag` tracks mastery cleanly.
   - Register the new CSV in `road_to_B1/<lang>/anki/manifest.json` with `"status": "pending"`.
   - Validate offline:
     ```bash
     python3 scripts/anki_sync.py --lang <lang> validate
     ```

6. **Sync to Anki via AnkiConnect**
   - Preview and push:
     ```bash
     python3 scripts/anki_sync.py --lang <lang> push road_to_B1/<lang>/anki/lesXX_<topic>.csv --dry-run
     python3 scripts/anki_sync.py --lang <lang> push road_to_B1/<lang>/anki/lesXX_<topic>.csv
     ```
   - If Anki Desktop / AnkiConnect is not open, leave the CSV validated and `"status": "pending"` in `manifest.json`, and tell Eduardo the exact command to run once Anki is open.

7. **Optional — Generate a hands-free spoken Duet drill**
   - Offer (or build when requested) a **12–14 item** interleaved Duet bundle (`road_to_B1/<lang>/audio/drills/Duet_N.duet.json` + `_listen_only.m4a`) via `python3 scripts/duet_drill.py build <spec.json> --lang <lang> --workers 3`, following the **Duet Conventions** in `AGENTS.md` (~70% new lesson + weakest Tier 1 topics from `qmatrix.xlsx`, ~30% spiral review, clean sequential `Duet N` name, slowed native model 2×, `15.0s+` attempt pause).
