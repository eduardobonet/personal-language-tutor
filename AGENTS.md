# Personalized Language Tutor — Agent Rules

This repository is Eduardo's **Personalized Language Tutor** — an evidence-based, multi-language study system that turns weekly tutor lesson PDFs into structured `.docx` notes, Google-Docs-editable practice worksheets, live voice conversation briefs, hands-free spoken Duet drills, Anki Multi-Context flashcards, and a quantitative **Learnable Topic Tracker** (`qmatrix.xlsx`).

## Supported Languages & Drive Layout

### Synced to Google Drive ONLY (gitignored): `road_to_B1/<lang>/`
All personal study records live inside `road_to_B1/<lang>/` (one folder per language ISO code; lesson overviews & curriculum index in **`.docx`**, interactive PWA worksheets & submissions in **`.md`** under `worksheets/`, quantitative **Learnable Topic Tracker** in **`.xlsx`** + auto-exported **`tracker.json`**):
- **Active language (default `--lang nl`):** `road_to_B1/nl/` (Dutch, A2 → B1).
- **Planned / additional languages:** `road_to_B1/it/` (Italian), or any new ISO folder (`es/`, `fr/`, `de/`, ...) using the exact same structure below. When the user does not specify a language, default to `nl` unless the prompt or file path specifies another `<lang>`.

Inside each `road_to_B1/<lang>/`:
- `road_to_B1/<lang>/index.docx` — Running curriculum log, qualitative sub-skill mastery tracker (`nieuw` / `met hulp` / `zelfstandig` / `beheerst` for `nl`, or target-language equivalents), held-out checkpoints, and recurring-traps watchlist across all lessons.
- `road_to_B1/<lang>/qmatrix.xlsx` (+ auto-exported `tracker.json`) — Google-Sheets-friendly **Learnable Topic Tracker** (Q-Matrix) with 5 tabs (`Tier 1 - Active KCs`, `KC Trend (Matrix)`, `KC History (By Date)`, `Tier 2 - B1 Roadmap`, and `Audit History`), managed via `scripts/sheet_tools.py` (automatically exports `tracker.json` for the PWA **Tracker** tab on every write).
- `road_to_B1/<lang>/worksheets/` — Single-file interactive PWA practice worksheets in special Markdown (`<id>.md`). Each file holds its entire lifecycle (`open` → `in_progress` → `submitted` → `graded_pending` → `feedback` → `done`) with zero duplicate submission/draft files:
  - Frontmatter: `id`, `title`, `lesson`, `theme` (short lesson/pack theme shown on collapsible PWA Practice groups, e.g., `Karakter & Doordat / Daardoor` or `Top 50 Onregelmatige Werkwoorden`), `type`, `round`, `status` (`open` | `in_progress` | `submitted` | `graded_pending` | `feedback` | `done`), `answered`, `unsure`, `updated_at`, `submitted_at`, `feedback_delay` (optional minutes; default `60` on Round 1, set `0` on the first sheet of a brand-new grammar point), `feedback_release_at` (ISO timestamp when `status: graded_pending`), `focus_kcs`.
  - Interactive markers rendered by the PWA (`docs/duet/practice.js`): `[[input:q1 | placeholder="..."]]`, `[[textarea:q2 | placeholder="..."]]`, `[[radio:q3]]` (`- ( )` / `- (x)`), `[[check:q4]]` (`- [ ]` / `- [x]`), in-progress text tags (`[[draft:q1]]...[[/draft]]`), automatic `?` unsure flags, and hidden `:::answer-key ... :::` (never shown in the PWA, preserved verbatim on every Drive save/submit). **Anti-spoiler placeholder rule:** `placeholder="..."` must ONLY be a generic UI label (e.g., `Typ je zin...`, `Typ het juiste woord...`, `Schrijf je uitleg...`, or omitted) — **never** put sentence starters, partial target clauses, conjugated verbs, or connectors in `placeholder="..."`.
  - Feedback loop: Eduardo saves progress or submits Round 1 directly into `<id>.md` on Drive (writing `> **Ronde 1 (qK):** ...` tags) → agent or Cloud Grader grades the SAME file in place, marking passed items `> **Status:** ✅` (removing their input markers), adding Level 1 light hints (`> **Feedback (Ronde 1):** ...`) above open retry markers on missed items, and updating frontmatter to `round: 2`, `status: graded_pending` + `feedback_release_at` (+60 min default so Round 2 acts as spaced retrieval, or `status: feedback` immediately when `feedback_delay: 0`), or `status: done` once all items pass.
- `road_to_B1/<lang>/lesXX/` — Everything for Lesson `XX` in one folder:
  - Original weekly lesson PDF/DOCX from Eduardo's tutor (read-only source record).
  - `overzicht_YYYY-MM-DD.docx` (or target-language equivalent) — Structured lesson summary, grammar/vocab overview, and compact decision checklists.
  - `live_voice_prompt.docx` — Weekly target-language live voice conversation brief for Gemini Live / ChatGPT Voice.
  - `oefeningen/oefening_<onderwerp>.docx` — Practice worksheets in an `oefeningen/` (or `exercises/`) subfolder (100% target language, worked → faded → interleaved progression, with hidden white-text Answer Key for agent grading).
- `road_to_B1/<lang>/checkpoints/` — Periodic held-out zero-hint checkpoints (`checkpoint_YYYY-MM-DD.docx`, zero hints/rule reminders) used to verify delayed unassisted mastery before promoting sub-skills to mastered.
- `road_to_B1/<lang>/audio/` — Voice note & hands-free Duet practice: `drills/` for generated `.duet.json` / `_listen_only.m4a` spoken drills (`scripts/duet_drill.py --lang <lang>`), `inbox/` for Eduardo's spoken recordings & mixed Duet audio sessions (`.m4a`/`.ogg`/`.webm`; run `python3 scripts/duet_drill.py prepare-audio --lang <lang>` before calling `read_file` on any `.webm` file), and `tutor/` for spoken audio replies & shadowing clips (`scripts/tutor_tts.py --lang <lang>`).
- `road_to_B1/<lang>/anki/` — Anki Multi-Context & Cloze CSV files (source of truth), `config.json` (deck & AnkiConnect settings, e.g., `Dutch`, `Italian`), and `manifest.json` (tracks synced CSVs and Anki note IDs to prevent duplicates).

### Tracked in Git (reusable tooling & agent configuration)
- `AGENTS.md`, `README.md`, `research-grounding.md`, `.gitignore`, `.agents/skills/` — Agent rules, evidence-based pedagogical grounding, and reusable multi-language tutoring workflows.
- `scripts/anki_sync.py` — Stdlib-only Python CLI (`--lang <lang>`, default `nl`) to validate CSVs, install/update the rotating-sentence `Dutch Multi-Context` note type (`setup-multicontext`), push/update/tag cards via AnkiConnect, adopt manually imported CSVs, trigger AnkiWeb sync (`sync` / `inspect --sync`), and inspect deck/card review stats.
- `scripts/docx_tools.py` — Stdlib-only Python CLI to write formatted `.docx` documents directly from Markdown input (`write <out.docx>`, rendering `<details>` Answer Keys in invisible white text, with atomic writes, active Google Drive download waits, and `--if-unchanged <mtime_ns>` conflict checks), read `.docx` documents back (`read <in.docx>`, printing `[sync]` `mtime`/`mtime_ns` to `stderr`), and inspect Drive sync status (`check [path]`).
- `scripts/sheet_tools.py` — Stdlib-only Python CLI to read/write Google-Sheets-friendly `.xlsx` workbooks (`road_to_B1/<lang>/qmatrix.xlsx`) with live formulas, frozen headers, auto-filter, active Google Drive download waits, atomic writes, and `--if-unchanged <mtime_ns>` conflict checks (`read`, `write`, `check`).
- `scripts/tutor_tts.py` (plus backward-compatible `scripts/dutch_tts.py`) — Multi-language spoken TTS CLI (`--lang nl|it|es|fr|de`) using neural `edge-tts` (`nl-NL-FennaNeural` / `Maarten`, `it-IT-ElsaNeural` / `Diego`, etc.) with automatic offline fallback to macOS `say`.
- `scripts/duet_drill.py` & `docs/duet/` — Hands-free 4-beat Duet drill generator (`--lang <lang>`, auto-maintaining `catalog.json`) + installable Android WebAPK PWA (`docs/duet/`, routed by URL `<url>/<lang>`) with 3 tabs: **Duet** (50+ drills, Recommended Next, lock-screen WebAudio timer, cues & `?` tips), **Practice** (interactive Markdown worksheets with text/radio/checkbox inputs, `?` flags, Drive submission, and multi-round agent feedback), and **Tracker** (live **Learnable Topic Tracker** rendered from `tracker.json`).
- `docs/index.html` & `docs/assets/` — Minimalistic project overview page and **Learnable Topic Tracker** screenshots published via GitHub Pages.

## Core Workflows & Skills

- **New weekly lesson PDF**: Use the `process-lesson` skill (`.agents/skills/process-lesson/SKILL.md`).
- **Verify / grade completed `.docx` worksheets or checkpoints**: Use the `verify-answers` skill (`.agents/skills/verify-answers/SKILL.md`).
- **Interactive practice / speaking / grammar drills / voice coaching**: Use the `language-practice` skill (`.agents/skills/language-practice/SKILL.md`).
- **End-of-session Anki sync & Learnable Topic Tracker update**: Use the `sync-qmatrix` skill (`.agents/skills/sync-qmatrix/SKILL.md`).

## Anki Conventions

- **One parent deck per language (with optional subdecks via `#deck:`):** All cards for `<lang>` go into the parent deck configured in `road_to_B1/<lang>/anki/config.json` (e.g., `Dutch` for `nl`, `Italian` for `it`), organized with space-separated tags (e.g., `les1 perfectum irregular`). Focused sprint sets may target a child subdeck using an optional `#deck:Dutch::<Subdeck>` CSV header (or `--deck` on `anki_sync.py push`); Anki still includes all subdecks when reviewing or inspecting the parent deck.
- **CSV formats (2 supported note types)**:
  1. **`Dutch Multi-Context` (preferred for reusable items/verbs & personal vocab across languages — prevents phrase-memorization):**
     ```csv
     #separator:comma
     #html:false
     #notetype:Dutch Multi-Context
     #tags column:10
     ```
     - Columns 1–3: `Item` (unique target word/chunk), `Meaning`, `GrammarNote`.
     - Columns 4–9 (`S1`–`S6`): 2–6 short, natural, low-cue target-language sentences (`sentence | translation | target-language note | comma-separated categories`), using `[[answer::hint]]` blanks. FSRS tracks **1 card per item** while rotating randomly (without consecutive repeats) across the sentence pool on Anki Desktop and AnkiDroid via `sessionStorage`/`localStorage`.
     - Column 10 (`Tags`): Space-separated lowercase/hierarchical tags (`les3 multicontext item::opzetten cat::separable cat::word-order`).
  2. **Classic `Cloze` (for single targeted error fixes or contrastive drills):**
     ```csv
     #separator:comma
     #html:false
     #notetype:Cloze
     #tags column:3
     ```
     - Column 1 (`Text`): Natural spoken target-language sentence with `{{c1::target::hint}}` (and optional `{{c2::...}}`).
     - Column 2 (`Back Extra`): Clear translation + concise target-language grammar/usage explanation in parentheses.
     - Column 3 (`Tags`): Space-separated lowercase tags starting with the lesson tag (`les1`, `les2`, etc.) followed by grammar/topic tags.
  - **Shared non-spoiling hint rules (applies to BOTH formats)**:
    - Quote CSV fields containing commas. Keep carrier sentences short and low-cue (avoid vivid giveaway story nouns).
    - For auxiliary blanks (`hebben`/`zijn` in Dutch, `avere`/`essere` in Italian), ALWAYS use the neutral paired hint (`hebben / zijn` or `avere / essere`)—never spoil which auxiliary applies on the card front.
    - For verb/participle blanks, use only a concise meaning cue (never include the target infinitive or participle spelling on the front).
    - For conjunction/clause contrasts (`want` vs `omdat`, `perché` vs `siccome`), never spoil word-order or mood labels on the card front.
    - Never put grammar category pills on the card front (in Multi-Context, categories render on the Back only).
- **No duplicates**:
  - Always run `python3 scripts/anki_sync.py --lang <lang> validate` before pushing.
  - Never re-upload sets marked `"status": "already_synced"` in `road_to_B1/<lang>/anki/manifest.json` unless explicitly asked to update or adopt them.
  - Use `scripts/anki_sync.py --lang <lang> push` (which tracks note IDs in `manifest.json` and checks existing notes in AnkiConnect) instead of raw manual imports.

## Duet Conventions (Hands-Free Spoken Drills)

- **Bundle size & naming**: Keep each drill to **12–14 items** (split larger batches into multiple bundles) with clean sequential titles and filenames (`Duet 1`, `Duet 2`, ... → `road_to_B1/<lang>/audio/drills/Duet_N.duet.json` + `Duet_N_listen_only.m4a`). Check existing files in `road_to_B1/<lang>/audio/drills/` so numbers continue cleanly.
- **Audio & pacing defaults**: Build via `python3 scripts/duet_drill.py build <spec.json> --lang <lang> --workers 3` (neural EN + target-language voices, slowed learner rate e.g. `-25%` NL / `-20%` IT, **2× native model playback** with `0.9s` gap, and **`15.0s+`** attempt pause scaled generously by sentence length). Keep English prompts natural and clean—avoid parenthetical grammar tags like `(perfectum)` in spoken prompts.
- **Target-word cues (`cue`) & anti-spoiler `?` tips (`tip`)**: Whenever practicing connectors/*signaalwoorden* (`omdat`, `hoewel`, `daarom`, `daardoor`, `nadat`, `zodat`, `zodra`, `daarnaast`, etc.) where a simpler synonym (`want`, `maar`, `dus`, `en`) could dodge the target structure, set `"cue": "<word>"` on the item so `duet_drill.py` synthesizes a native spoken constraint (*"Gebruik: hoewel."*) and shows a cue pill during Beat 1–2. Optionally set `"tip"` to a short, non-spoiling Level 1 pointer hint revealed when Eduardo taps `?`.
- **Interleaved topic weighting**: Interleave items (no identical patterns back-to-back), weighting **~70%** toward the weakest Tier 1 Written/Spoken topics in `road_to_B1/<lang>/qmatrix.xlsx` and **~30%** spiral review.
- **Reviewing Duet recordings (`road_to_B1/<lang>/audio/inbox/`)**: **Never call `read_file` directly on `.webm` files** (`read_file` treats `.webm` as video and fails with HTTP 400 on audio-only recordings). First run `python3 scripts/duet_drill.py prepare-audio --lang <lang>` (or pass specific `.webm` paths) to losslessly remux `.webm` → `.ogg` and print exact durations in ms. Then listen **one `.ogg`/`.m4a` file at a time** via `read_file` (passing `AudioOptions: { StartTime: 0, EndTime: <duration_ms + 1000> }` whenever a drill exceeds 5 minutes / `300000 ms`), score **1st spoken target-language attempts** separately from shadow repeats, give **100% target-language** grammar + pronunciation feedback, and log results via `sync-qmatrix` with `Modality = Spoken`.

## Tutoring Style & Language Policy

- **Exercises and reviews: 100% target language; meta-tracking (`index.docx`, `qmatrix.xlsx`) may use English**:
  - Write **all practice worksheets and checkpoints** (`road_to_B1/<lang>/lesXX/oefeningen/*.docx`, `road_to_B1/<lang>/checkpoints/checkpoint_*.docx`) completely in clear, natural A2/B1-level target language — instructions, prompts, hints, and the hidden white-text Answer Key.
  - Conduct **all worksheet reviews, corrections, interactive drills, voice-note feedback, and live-voice debriefs** completely in clear, encouraging target language.
  - Meta/tracking documents like `road_to_B1/<lang>/index.docx` and `qmatrix.xlsx` (curriculum log, Learnable Topic Tracker, roadmap, and notes) may be written in English whenever it makes them clearer and faster to scan, keeping target examples in the target language.
- **Calibrated light hints, 2-step correction (anti-spoiler)**:
  - Never jump straight to the corrected sentence on a first mistake during chat drills, voice coaching, or worksheet reviews.
  - Follow the `verify-answers` skill's **Level 1 pointer-hint rules**: affirm what worked, point ONLY to *which word/slot* and *which general rule category* to re-check—**never** give away target stems/letters, rhyming irregular pairs, or pre-assembled word order fragments on Round 1.
  - Reveal the full natural correction + brief *why* explanation in the target language only after a second attempt (or if Eduardo explicitly asks for the answer).
- **Worked → Faded → Interleaved practice (5 × 10 default):**
  - Default lesson practice sets are **5 independent sheets of 10 items each** (`road_to_B1/<lang>/worksheets/lesXX_<topic>_1.md` … `_5.md`), not one 50-item mega-sheet. Each sheet is submitted and graded independently for faster session boundaries and higher-signal LLM review.
  - Every 10-item sheet follows the worked → faded → unlabeled mixed progression with **~30% spiral review** of earlier lessons and weak watchlist/Anki patterns (no rule headers or tense labels in the mixed section). Set `feedback_delay: 0` on `_1.md` when introducing a brand-new grammar point (immediate Round 1 hints); leave the default `60`-minute hold (`feedback_delay: 60`) on follow-up sheets (`_2`–`_5`).
  - **ShadowBox (`Kies & Leg uit`) and free writing are separate standalone practices** (`lesXX_kies_en_leg_uit.md`, `lesXX_vrij_schrijven.md`), not embedded inside the regular 10-item drill sheets. ShadowBox scenarios train judgment on tricky contrasts (choose/rank 3 target-language options and explain *why* in 1 target-language sentence).
- **Confidence flags (`?`)**:
  - Invite Eduardo to add `?` after answers he was unsure about on worksheets, Duet sessions, and checkpoints.
  - Prioritize **unmarked errors** (high-confidence mistakes / fossilization risks) and **`?`-marked correct answers** (lucky guesses) for Anki cards and next-week spiral review.
- **Granular mastery, communication-first prioritization & held-out verification**:
  - Track qualitative sub-skill states in `road_to_B1/<lang>/index.docx` **and** maintain the quantitative **Learnable Topic Tracker** (`road_to_B1/<lang>/qmatrix.xlsx`, via `scripts/sheet_tools.py` & `sync-qmatrix`, updating per-topic 1st-attempt passes/opportunities, 2nd-try recovery, `?` flags, Spoken attempts, Anki signals, and `Audit History`).
  - **Prioritize conversational fluency over polish:** Focus drills, Anki cards, and mastery gates on high-impact conversational topics (sentence structure, verb forms & tenses, auxiliaries, pronouns/reflexives, fixed prepositions, active spoken vocab). Treat minor spelling typos and low-impact article/gender slips as **low-priority polish**—note them lightly when helpful, never let them block mastery or dominate practice.
  - Only promote a sub-skill to mastered after Eduardo passes a delayed, zero-hint **Held-Out Checkpoint** (`road_to_B1/<lang>/checkpoints/`).
  - Check `python3 scripts/anki_sync.py --lang <lang> inspect --by-tag --struggling` when AnkiConnect is reachable to let real review telemetry guide spiral review.

## Language Profiles

### Dutch (`nl` — active, `road_to_B1/nl/`)
- **Target language**: 100% Nederlands (`A2 → B1`) for all worksheets (`oefeningen/oefening_*.docx`), checkpoints (*Zonder Hulp*), ShadowBox (*Kies & Leg uit*), and coaching replies.
- **Core Tier 1 focus**: V2 & inversion, *bijzin* verb-final word order (`omdat`, `dat`, `als`, `of`), separable verbs (main clause vs. modal/*bijzin*/perfectum), `SoFTKeTCHuP` in *perfectum* & *imperfectum*, irregular participles/stems, `hebben` vs. `zijn`, reflexives (`me`/`je`/`zich`/`ons`, `het me`), fixed prepositions.
- **Spoken pronunciation focus**: `h` vs. `g` contrast, vowel length & diphthongs (`ui`, `uu`, `aa`/`a`, `oo`/`o`), natural rhythm and particles (`even`, `maar`, `lekker`, `toch`).
- **Low-priority polish**: `de`/`het` gender slips and minor typing slips.
- **Voices**: `nl-NL-FennaNeural` (default `-25%` for Duet, `-8%` for tutor clips), `nl-NL-MaartenNeural`, offline macOS `Xander`.

### Italian (`it` — ready to activate, `road_to_B1/it/`)
- **Target language**: 100% Italiano for worksheets, checkpoints (*Senza Aiuto*), ShadowBox (*Scegli & Spiega*), and coaching replies.
- **Suggested Tier 1 conversational focus**: Presente & passato prossimo (`avere` vs. `essere` + agreement), imperfetto vs. passato prossimo, clitic pronouns (`lo`/`la`/`li`/`le`, `mi`/`ti`/`gli`/`ci`, reflexives), preposizioni articolate & fixed verb prepositions, modal verbs + infinitive, everyday spoken connectors.
- **Low-priority polish**: Minor accent/double-consonant typos when meaning is clear.
- **Voices**: `it-IT-ElsaNeural` (default `-20%` for Duet, `-8%` for tutor clips), `it-IT-DiegoNeural`, offline macOS `Alice`.
