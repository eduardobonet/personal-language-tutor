---
name: verify-answers
description: >-
  Use this skill whenever Eduardo asks to check, verify, or grade completed (or
  partially completed) .docx worksheets, ShadowBox sheets, or held-out
  checkpoints in road_to_B1/<lang>/ (default nl). Enforces Google Drive sync
  checks, 100% target-language feedback, communication-first triage, and strict
  anti-spoiler light-hint calibration on Round 1.
---

# Verify Worksheet & Checkpoint Answers (`road_to_B1/<lang>/`)

Use this workflow whenever checking Eduardo's answers in any single-file interactive PWA Markdown worksheet (`road_to_B1/<lang>/worksheets/<id>.md`, which contains Eduardo's `> **Ronde N (qK):**` responses AND the hidden `:::answer-key ... :::` at the bottom), any `.docx` worksheet (`road_to_B1/<lang>/lesXX/oefeningen/*.docx`), or any held-out checkpoint (`road_to_B1/<lang>/checkpoints/*.docx`). Default `<lang>` to `nl` when unspecified.

> **Single-File PWA Markdown Feedback Loop (`worksheets/<id>.md`):**
> When grading a PWA `.md` worksheet (`status: submitted`, `round: N`):
> 1. Edit the **same file** (`road_to_B1/<lang>/worksheets/<id>.md`) in place — keep every original question, Eduardo's `> **Ronde N (qK):** ...` history, and the `:::answer-key ... :::` block at the bottom intact.
> 2. On solid/passed items: remove the `[[input:...]]` / `[[radio:...]]` / `[[check:...]]` / `[[textarea:...]]` marker (keeping options and `> **Ronde N (qK):** ...`) and add `> **Status:** ✅ Goed!`.
> 3. On items needing a 2nd/3rd chance: add `> **Feedback (Ronde N):** <strict Level 1 light hint in target language>` right after `> **Ronde N (qK):** ...`, and place a clean retry marker (`[[input:qK | ...]]` / `[[radio:qK]]` with all `- ( )` unchecked / `[[check:qK]]` with all `- [ ]` unchecked / `[[textarea:qK]]`) right underneath so the PWA renders a fresh retry box!
> 4. Update frontmatter to `round: <N+1>`, `answered: 0/<open_count>`, `updated_at: <ISO>`, and:
>    - If all items passed: `status: done`.
>    - If grading **Round 1** with open items and `feedback_delay` is not `0` (default `60` min): set `status: graded_pending` and `feedback_release_at: <now + delay ISO UTC>` so the PWA holds Round 1 hints for spaced Round 2 retrieval (unless Eduardo asks for immediate feedback in chat).
>    - If `feedback_delay: 0` (e.g., first sheet of a brand-new grammar point) or grading Round 2+: set `status: feedback` immediately. The PWA highlights unlocked sheets as **`FEEDBACK · R2`** across all devices.
> 5. Grade each 10-item sheet independently as soon as it is submitted — never wait for all 5 sheets of a lesson set to be completed.

The #1 goal of Round 1 verification is **productive retrieval without spoilers**: give just enough of a pointer for Eduardo to diagnose and repair his own sentence—never hand him letters, stems, rhyming hints, or pre-assembled word fragments that let him reconstruct the answer mechanically.

## Steps

### 1. Read the file & verify Google Drive sync freshness
- Read the target `.docx` via:
  ```bash
  python3 scripts/docx_tools.py read <path.docx>
  ```
  *(Note: the hidden white-text Answer Key at the bottom is extracted automatically; check `[sync] mtime=...` on `stderr`.)*
- **Stale / partial sync check:** Before grading, compare `[sync] mtime` against what Eduardo said he completed. If the last 1–3 items of his claimed section are blank or cut off mid-sentence, flag that briefly in the target language rather than grading unsynced blanks as errors.
- If helpful for context, check current priorities in `road_to_B1/<lang>/qmatrix.xlsx` (`python3 scripts/sheet_tools.py read road_to_B1/<lang>/qmatrix.xlsx -q`) or `road_to_B1/<lang>/index.docx`.

### 2. Grade internally & triage by conversational priority
- Compare every completed item against the Answer Key (and accept any other 100% natural spoken phrasing in the target language, even if it differs slightly from the key!).
- Separate findings into two buckets:
  1. **Tier 1 (High Priority — Conversational Structure):** word order, subordinate clauses, separable/compound verbs, tenses & irregulars, auxiliaries (`hebben`/`zijn`, `avere`/`essere`), pronouns & reflexives, fixed prepositions, core verb conjugation.
  2. **Tier 3 (Low Priority — Polish):** minor typing slips and low-impact article/gender slips (`de`/`het`, minor accent typos when meaning is clear).
- **Triage rule:** On Round 1, **never** send Eduardo back to fix pure typos or low-priority polish when the grammar/structure is already solid. Mark those sentences ✅ (optionally noting 1–2 obvious typos lightly in parentheses at Round 2 wrap-up).
- **Confidence flags (`?`):**
  - Unmarked Tier 1 errors = highest priority.
  - `?`-marked correct answers = lucky guesses (mark ✅ now, and briefly confirm *why* it's right during Round 2 wrap-up so the rule sticks).

### 3. Branch: Normal Worksheet vs. Held-Out Checkpoint

#### A. Normal Worksheet / ShadowBox — Round 1 (Light Hints Only, 100% Target Language)
1. **Lead with wins:** List every item that is already grammatically solid (keep it brisk and encouraging).
2. **Batch shared rules cleanly:** If 3+ items miss the exact same underlying rule (e.g., *bijzin* word order across `#31–36`), state the **general rule once** at the top and give a 1-line slot pointer per sentence. Cap hints at ~5–6 focus items per turn so working memory isn't overloaded.
3. **Apply Strict Level 1 Light-Hint Calibration (ANTI-SPOILER GUARDRAILS):**
   - **DO (Level 1 — Pointer + General Category ONLY):**
     - Point to *which word/slot* to re-check and *which general rule category* applies (Dutch examples):
       - ✅ *"Zin 25: Kijk naar de volgorde van `me` en `het`."*
       - ✅ *"Zin 26: Twee checks — de tijd van `kunnen` (imperfectum) én dezelfde volgorde-check als bij 25."*
       - ✅ *"Zin 11: Check het werkwoord in het imperfectum (stam + uitgang)."*
       - ✅ *"Zin 19: Check of `ergeren` wel of geen `ge-` krijgt in het perfectum."*
       - ✅ *"Zin 21: De vorm `afgevraagd` klopt! Kijk alleen nog naar waar de bijzin `hoe...` in de zin staat."*
       - ✅ *"Zin 29: Je begin klopt helemaal — er mist alleen nog één woord aan het einde."*
   - **NEVER DO on Round 1 (Banned "Too-Strong Tips"):**
     - ❌ **No spelling/letter giveaways:** Never write out the target stem, vowel length, or letter trick (banned: *"houd de lange `aa` in `schaam`"*, *"de stam is `haast`, houd de `t` erin"*, *"schrijf `eë`"*).
     - ❌ **No rhyming/parallel irregular giveaways:** Never give a twin irregular verb that directly hands over the target form (banned: *"denk aan `dragen → droeg`"* for `vragen → vroeg`).
     - ❌ **No pre-assembled sentence fragments or exact slot dictation:** Never quote the fixed word order or tell him which exact words to glue where.
     - ❌ **No binary giveaways:** Never rule out one half of a two-option choice so the other option is obvious without thinking (instead just say *"Check `-te`/`-de` via SoFTKeTCHuP"* or *"Check `avere`/`essere`"*).
4. **Mandatory Pre-Send Spoiler Self-Check:**
   - Before sending your Round 1 reply, check EVERY hint against this question:
     > *"Could Eduardo mechanically assemble the answer from my hint without recalling the target-language rule or verb form himself?"*
   - If **yes**, delete the giveaway and strip the hint back to a pure slot/category pointer!
5. Invite Eduardo to do his 2nd attempt (in the doc or in chat) — or let him know he can always ask for the full answers right away if stuck.

#### B. Held-Out Checkpoint (`road_to_B1/<lang>/checkpoints/*.docx`)
- **Zero coaching before scoring!** Grade strictly after full submission and record 1st-attempt accuracy per topic cleanly first.
- Celebrate mastered skills eligible for promotion.
- For misses: either reveal the concise natural answer + target-language explanation OR offer a quick optional 2nd attempt with strict Level 1 hints before revealing—always logging the **1st-attempt** score as the official checkpoint result.

### 4. Round 2 — Wrap-Up & Concise Explanation (100% Target Language)
- Re-read the `.docx` via `scripts/docx_tools.py read <path>` (verifying updated `[sync] mtime`!).
- Confirm every item Eduardo fixed on his 2nd attempt.
- For any item still wrong (or if Eduardo asked for the answers):
  - Show the clean, natural target-language sentence clearly.
  - Give **1 concise target-language explanation** tied to the decision rule.
  - Keep any Tier 3 polish remarks brief and clearly secondary.
- Note honestly for Learnable Topic Tracker scoring whether a fix was:
  - **Unassisted 2nd try** (counts toward `TK Fixed`), vs.
  - **Google-assisted / post-reveal** (do **not** count as unassisted `TK Fixed`).

### 5. Handoff to `sync-qmatrix`
- At the end of a completed batch or session (or when Eduardo asks to wrap up / sync), run the **`sync-qmatrix`** skill to update **`road_to_B1/<lang>/qmatrix.xlsx`** (per-topic credit assignment + `Audit History` + AnkiWeb sync) and qualitative sub-skill notes in **`road_to_B1/<lang>/index.docx`**.
