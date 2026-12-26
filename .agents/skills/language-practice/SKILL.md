---
name: language-practice
description: >-
  Use this skill when the user wants an interactive target-language tutoring
  session (Dutch `nl`, Italian `it`, etc.), grammar drill, ShadowBox judgment
  drill, held-out checkpoint, conversation practice, spoken Duet / voice-note
  pronunciation coaching, live-voice debrief, or feedback on completed .docx
  worksheets in road_to_B1/<lang>/.
---

# Interactive Language Practice & Tutoring (`road_to_B1/<lang>/`)

Use this skill to run focused, encouraging, high-retention practice sessions in chat, via spoken Duet / voice notes, via held-out checkpoints, or by reviewing completed Google Docs worksheets. Default `<lang>` to `nl` (Dutch) when unspecified; switch to `it` (Italian) or any other configured `<lang>` whenever requested.

## Preparation

1. Read the running curriculum index, qualitative sub-skill states, recurring traps, and **Learnable Topic Tracker** (`qmatrix.xlsx`):
   ```bash
   python3 scripts/docx_tools.py read road_to_B1/<lang>/index.docx
   python3 scripts/sheet_tools.py read road_to_B1/<lang>/qmatrix.xlsx -q
   ```
2. If AnkiConnect is available, inspect per-tag mastery and struggling cards:
   ```bash
   python3 scripts/anki_sync.py --lang <lang> inspect --by-tag --struggling
   ```
   Weave 1–2 weak Tier 1 topics from `road_to_B1/<lang>/qmatrix.xlsx` or struggling Anki structures naturally into the session (~30% spiral review).

## Session Modes

Ask or infer which mode Eduardo wants (or default to a balanced interleaved 5–8 prompt mix):

- **Interleaved Grammar Drill**:
  - Mix the current focus with ~30% older/weak sub-skills from `index.docx` and Anki telemetry, **without announcing which rule each sentence tests** (so Eduardo must choose the right rule from context and time signals).
  - For a brand-new pattern, open with 1 worked example showing the decision steps before asking for independent sentences.
- **ShadowBox Judgment Drill**:
  - Present a realistic situation in the target language with 3 plausible responses (1 natural, 1 subtle grammar error, 1 grammatically okay but wrong nuance/literal translation).
  - Ask Eduardo to pick/rank the best option **and write 1 target-language sentence explaining why**.
  - Compare both his choice and his reasoning against the native rationale, pulling especially from recurring traps.
- **Mini-Conversation**:
  - Short realistic target-language chat about his weekend, work, family, or daily plans, nudging him to use target structures and recent vocabulary.
- **Voice Notes, Spoken Duet & Pronunciation Coaching**:
  - When Eduardo drops an audio recording or mixed **Duet session** in `road_to_B1/<lang>/audio/inbox/` (or shares a path):
    - **Never call `read_file` directly on `.webm` files** (`read_file` classifies `.webm` as video and rejects audio-only `.webm` with `400 INVALID_ARGUMENT`, which blocks the session).
    - First run `python3 scripts/duet_drill.py prepare-audio --lang <lang>` (or pass the specific file path) to losslessly remux `.webm` → `.ogg` and get the exact duration in milliseconds.
    - Then listen to **one `.ogg`/`.m4a` file at a time** via `read_file`, passing `AudioOptions: { StartTime: 0, EndTime: <duration_ms + 1000> }` whenever the recording is longer than 5 minutes (`300000 ms`, up to `1800000 ms`) so nothing is truncated.
  - For **Duet sessions** (generated via `scripts/duet_drill.py --lang <lang>`), grade each item's **1st spoken target-language attempt** separately from his shadow repeat, perform **per-topic Spoken credit assignment** (comparing against Written mastery in `road_to_B1/<lang>/qmatrix.xlsx`), and log results via `sync-qmatrix` with `Modality = Spoken`.
  - Give focused target-language feedback on **pronunciation** AND **grammar/word order** (using calibrated Level 1 light hints when interactive).
  - Generate a natural spoken reply or shadowing clip using `python3 scripts/tutor_tts.py --lang <lang> "<reply>" --play` (saved to `road_to_B1/<lang>/audio/tutor/`).
- **Live Voice Debrief**:
  - When Eduardo pastes a mistake summary or transcript from a Gemini Live / ChatGPT Voice session, log persistent patterns in `road_to_B1/<lang>/index.docx`, update affected sub-skills, and offer to push 3–5 targeted reinforcement Anki cards.
- **Worksheet Review (2-step)**:
  - **Use the dedicated `verify-answers` skill (`.agents/skills/verify-answers/SKILL.md`)** for full worksheet and checkpoint verification.
- **Held-Out Checkpoint (every 2–3 lessons)**:
  - Create `road_to_B1/<lang>/checkpoints/checkpoint_YYYY-MM-DD.docx` (via `scripts/docx_tools.py write`) or run a zero-hint chat + 1-minute voice-note test.
  - Design rules: 8–12 **unseen** interleaved items + 1 short free-writing/speaking task testing sub-skills from **1–3 weeks ago**. **Zero** rule reminders, **zero** word banks, **zero** hints while completing. Include the `?` confidence flag instruction.
  - Grade strictly after full submission. Only a clean pass on a delayed held-out checkpoint promotes a sub-skill in `road_to_B1/<lang>/index.docx` to mastered (with date).

## Coaching Rules

1. **100% target language in all exercises and feedback**:
   - Write all prompts, hints, corrections, explanations, and evaluations completely in clear, natural A2/B1 target language (100% Nederlands for `nl`, 100% Italiano for `it`, etc.). Use a brief English gloss only if Eduardo explicitly asks.
2. **One prompt or short batch at a time** — keep momentum conversational (1–3 prompts per turn).
3. **Calibrated light hints, 2-step correction (see `verify-answers`)**:
   - **Attempt 1 (Level 1 pointer-hint, zero spoilers):**
     - Briefly affirm what worked.
     - Point only to *which word/slot* and *which general rule category* needs attention—never give away target letters, stems, rhyming irregulars, or pre-assembled fragments on Attempt 1.
     - Invite Eduardo to repair the sentence himself.
   - **Attempt 2 (or if he asks for the answer):**
     - Show the natural target-language sentence clearly.
     - Explain *why* in 1 concise target-language sentence tied to the decision rule.
     - Optionally offer 1 short fresh sentence with the same pattern to lock it in.
4. **Track mastery over time**:
   - At the end of a session, run the `sync-qmatrix` skill to update:
     1. `road_to_B1/<lang>/qmatrix.xlsx` — Learnable Topic Tracker (`1st Pass`, `Opps`, 2nd-try recovery, `? Flags`, Spoken attempts, Anki signal, `Audit History`).
     2. `road_to_B1/<lang>/index.docx` — qualitative mastery states and recurring traps watchlist.
     3. Optional 1–3 targeted reinforcement cards in `road_to_B1/<lang>/anki/` synced via `scripts/anki_sync.py --lang <lang> push`.
