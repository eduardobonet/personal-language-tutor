# Personalized Language Tutor

**No gamification. Real evidence-backed learning. Built to augment IRL lessons.**  
Your goals, your pace, using your own AI (**Antigravity, Claude Code, OpenCode, Codex**, ...).

An evidence-based, multi-language tutoring workspace that turns weekly tutor lesson PDFs into `.docx` study overviews, Google-Docs-editable practice worksheets, live voice conversation briefs, hands-free spoken Duet drills, Anki Multi-Context flashcards synced via AnkiConnect, and an empirical **Learnable Topic Tracker**.

> **Quick Start (Agent-First):** Click **[Use this template](https://github.com/eduardobonet/personal-language-tutor/generate)** to create your own repository, clone it, open it in your AI coding agent, and ask it to read **[SETUP.md](SETUP.md)** and walk you through setup for your target language.  
> **Project Overview & Live Apps:** Published via GitHub Pages at `https://eduardobonet.github.io/personal-language-tutor/` (`docs/index.html`) and `/duet/` (multi-language hands-free mobile Duet PWA).

## Folder Structure

```text
.
├── road_to_B1/                          # Synced with Google Drive ONLY (gitignored)
│   ├── nl/                              # Dutch (active)
│   │   ├── index.docx                   # Running curriculum log, qualitative mastery & watchlist
│   │   ├── qmatrix.xlsx                 # Learnable Topic Tracker (+ auto-exported tracker.json for PWA)
│   │   ├── worksheets/                  # Single-file interactive Markdown worksheets (*.md: drafts, rounds, feedback & answer key)
│   │   ├── les01/, les02/, ...          # One folder per lesson (PDF + overview + live voice brief)
│   │   │   ├── overzicht_YYYY-MM-DD.docx
│   │   │   ├── live_voice_prompt.docx
│   │   │   └── oefeningen/              # 100% target-language worksheets (hidden white Answer Key)
│   │   ├── checkpoints/                 # Delayed zero-hint checkpoints (e.g. Zonder Hulp)
│   │   ├── audio/                       # drills/ (.duet.json), inbox/ (recordings) & tutor/ (TTS replies)
│   │   └── anki/                        # Multi-Context & Cloze CSV decks, config.json, and manifest.json
│   └── it/                              # Italian (or any new ISO language code — same layout!)
├── scripts/                             # Multi-language CLI tooling (anki_sync.py, docx_tools.py, sheet_tools.py, tutor_tts.py, duet_drill.py)
├── cloud_grader/                        # Optional Cloud Run + Vertex AI Gemini auto-grader (see cloud_grader/README.md)
├── docs/                                # GitHub Pages site: project index (index.html), tracker screenshots (assets/), and Duet PWA (duet/)
├── tests/                               # Stdlib unittest suite (scripts, PWA JS, live workspace integrity)
├── AGENTS.md                            # Always-on tutoring, multi-language & Anki conventions for the AI agent
├── research-grounding.md                # Learning-science claims & design rules behind this setup
└── .agents/skills/                      # Reusable workflows (process-lesson, language-practice, verify-answers, sync-qmatrix)
```

## Adding a New Language (e.g., Italian `it`)

1. Create `road_to_B1/it/` with `anki/config.json` (setting `"deck": "Italian"`), `audio/drills/`, `audio/inbox/`, `audio/tutor/`, and `checkpoints/`.
2. Drop your first lesson PDF into `road_to_B1/it/les01/` and run `process-lesson` for `it`.
3. Pass `--lang it` to any CLI tool (`anki_sync.py`, `duet_drill.py`, `tutor_tts.py`) and open `<your-site>/it` (or `<your-site>/duet/it`) for the Italian Duet PWA.

## One-Time Setup

### 1. Google Drive Sync (`road_to_B1/`)
Point **Google Drive for Desktop** (`Preferences → My Mac → Add folder`) to **`road_to_B1/`** so all language folders (`nl/`, `it/`, ...) sync automatically to Drive while Git stays clean with only reusable tooling, docs, and the static web app.

### 2. AnkiConnect & Multi-Context Note Type
To let `scripts/anki_sync.py` push, update, tag, and inspect cards directly in Anki Desktop:

1. Open **Anki** (`/Applications/Anki.app`).
2. Go to **Tools → Add-ons → Get Add-ons...**
3. Enter code **`2055492159`** (AnkiConnect) and click **OK**.
4. Fully quit (`Cmd+Q`) and reopen Anki.
5. Verify the connection and install the rotating-sentence Multi-Context note type:
   ```bash
   python3 scripts/anki_sync.py --lang nl status
   python3 scripts/anki_sync.py --lang nl setup-multicontext
   ```

### 3. Neural TTS (`edge-tts`, optional)
`scripts/tutor_tts.py` and `scripts/duet_drill.py` automatically use `.venv/bin/edge-tts` for neural voices (`en-US-AndrewNeural`, `nl-NL-FennaNeural`/`Maarten`, `it-IT-ElsaNeural`/`Diego`, etc.) and fall back to macOS `say` (`Xander`, `Alice`, ...) offline:
```bash
python3 -m venv .venv
.venv/bin/pip install edge-tts
```

### 4. Hands-Free Duet PWA + Google Drive Sign-In (GitHub Pages & Google Cloud Console)
`docs/duet/` is an **installable Android WebAPK PWA** (100% static, zero backend) routed by URL (`<site>/nl`, `<site>/it`, or `<site>/duet/<lang>`) with 3 tabs:
- **Duet**: Loads `.duet.json` drills + `catalog.json` from `road_to_B1/<lang>/audio/drills/`, recommends your next unplayed/due drill across 50+ drills, records mixed audio (`.m4a`/`.ogg`/`.webm`) with lock-screen WebAudio timing, and uploads to `audio/inbox/`.
- **Practice**: Renders single-file interactive Markdown worksheets (`road_to_B1/<lang>/worksheets/*.md`, default **5 × 10-item sheets** per lesson + standalone ShadowBox/free-writing sheets) with text boxes, radio choices, checkboxes, `?` flags, auto-saved cross-device progress, submitted round tags, optional spaced feedback hold (`graded_pending` / `feedback_release_at`), and in-place multi-round agent/AI feedback.
- **Tracker**: Displays your live **Learnable Topic Tracker** (`road_to_B1/<lang>/tracker.json`, auto-exported by `sheet_tools.py`).

Because browser mic recording and Google OAuth require **HTTPS**, complete these steps once:

1. **Enable GitHub Pages (HTTPS host):**
   - In your GitHub repo (`Settings → Pages → Build and deployment`), set **Source** = `Deploy from a branch`, **Branch** = `main`, **Folder** = `/docs`, and click **Save**.
   - Project overview: `https://<github-username>.github.io/<repo-name>/`
   - Duet PWA: `https://<github-username>.github.io/<repo-name>/duet/`
2. **Create a private OAuth Web Client ID in Google Cloud Console:**
   - Open [Google Cloud Console](https://console.cloud.google.com/) and create or select any personal project.
   - Go to **APIs & Services → Library**, search for **Google Drive API**, and click **Enable**.
   - Go to **Google Auth Platform → Audience** (OAuth consent screen):
     - Choose **External** user type.
     - Keep Publishing status in **`Testing`** mode (do **not** click *Publish App*—Testing mode requires zero Google app verification!).
     - Under **Test users**, click **+ Add users**, enter the **exact Gmail address** you sign into on Chrome, and click **Save**.
   - Go to **Google Auth Platform → Clients → Create Client → Web application**:
     - Under **Authorized JavaScript origins**, add:
       - `https://<github-username>.github.io`
       - `http://127.0.0.1:8787` *(optional, for local testing via `python3 scripts/duet_drill.py serve`)*
     - Click **Create** and copy the **Client ID** (`....apps.googleusercontent.com`). *(No Client Secret is needed.)*
3. **Connect on Android Chrome:**
   - Open `https://<github-username>.github.io/<repo-name>/nl?client_id=YOUR_CLIENT_ID` once (saves your Client ID in `localStorage` and strips it from the URL).
   - Tap **Sign in to Google Drive** → on Google's unverified Testing-mode screen, tap **Continue** → your drills from `road_to_B1/<lang>/audio/drills/` load automatically with a **Recommended Next** card and `All / New / Due / Done` filters.
   - Tap **⋮ → Add to Home screen** in Chrome to install it as an offline-capable PWA.
4. **Controls & troubleshooting:**
   - **Earbuds / Lock-screen controls:** Play/Pause pauses timer & recorder; **Next** advances to the next beat early (or advances in **Self-paced** mode); **Prev** repeats the current phrase or goes back.
   - **If you see *"Access blocked: has not completed the Google verification process"*:** Check **Google Auth Platform → Audience** and confirm Publishing status is **`Testing`** (not *In production*) and your exact Gmail is saved under **Test users**.
   - **Token lifetime:** Your OAuth token and email login hint are cached in `localStorage` so page reloads stay signed in for ~1 hour; after 1 hour, tapping Sign in skips the account picker.

### 5. Optional Automatic Worksheet Review (Google Cloud Run + Vertex AI Gemini)
To grade submitted single-file worksheets automatically (~5–15s after tapping **Submit**) and update `qmatrix.xlsx` + `tracker.json` on Drive without keeping API keys in the browser, deploy [`cloud_grader/`](cloud_grader/README.md) to Google Cloud Run (scales to zero, locked strictly to your Google account). See [`cloud_grader/README.md`](cloud_grader/README.md) for the full copy-paste setup commands.

## Weekly Workflow

1. Drop the new lesson PDF into `road_to_B1/<lang>/lesXX/`.
2. Ask the agent to process the new lesson (`process-lesson` skill):
   - Creates `road_to_B1/<lang>/lesXX/overzicht_YYYY-MM-DD.docx` and updates `road_to_B1/<lang>/index.docx`.
   - Creates editable 100% target-language worksheets (`road_to_B1/<lang>/lesXX/oefeningen/*.docx`, with hidden white-text Answer Key) and `live_voice_prompt.docx`.
   - Creates a validated Anki CSV in `road_to_B1/<lang>/anki/` and pushes new cards via `scripts/anki_sync.py --lang <lang> push`.
   - Optionally builds a 12–14 item hands-free Duet bundle in `road_to_B1/<lang>/audio/drills/`.
3. Complete worksheets in Google Docs, verify answers with calibrated light hints (`verify-answers` skill), run hands-free Duet drills, or drop voice notes in `road_to_B1/<lang>/audio/inbox/`.
4. At the end of a study session, run the `sync-qmatrix` skill to sync AnkiWeb telemetry and update `road_to_B1/<lang>/qmatrix.xlsx` (Learnable Topic Tracker) plus `road_to_B1/<lang>/index.docx`.

## CLI Reference

### `.docx` Notes & Worksheets (`scripts/docx_tools.py`)
```bash
# Write a formatted .docx directly from Markdown stdin (hides <details> Answer Key in white text)
python3 scripts/docx_tools.py write road_to_B1/nl/les01/oefeningen/oefening_perfectum.docx < draft.md

# Conflict-safe update (pass mtime_ns printed by `read` to avoid clobbering a concurrent Drive sync)
python3 scripts/docx_tools.py write road_to_B1/nl/index.docx --if-unchanged <mtime_ns> < index.md

# Read any .docx document (prints [sync] mtime/mtime_ns on stderr, plain text on stdout)
python3 scripts/docx_tools.py read road_to_B1/nl/les01/oefeningen/oefening_perfectum.docx

# Check Google Drive staging folder and recent .docx modification times across languages
python3 scripts/docx_tools.py check road_to_B1
```

### Learnable Topic Tracker Spreadsheet (`scripts/sheet_tools.py`)
```bash
# Read road_to_B1/<lang>/qmatrix.xlsx as Markdown tables or structured --json
python3 scripts/sheet_tools.py read road_to_B1/nl/qmatrix.xlsx
python3 scripts/sheet_tools.py read road_to_B1/nl/qmatrix.xlsx --json

# Conflict-safe atomic write from JSON spec
python3 scripts/sheet_tools.py write road_to_B1/nl/qmatrix.xlsx --if-unchanged <mtime_ns> --input tracker_spec.json

# Check Google Drive staging folder and .xlsx sync timestamps
python3 scripts/sheet_tools.py check road_to_B1
```

### Voice & Duet Practice (`scripts/tutor_tts.py`, `scripts/duet_drill.py`)
```bash
# Generate spoken target-language audio (neural edge-tts + offline macOS fallback)
python3 scripts/tutor_tts.py --lang nl "Hoi Eduardo! Wat heb je dit weekend gedaan?" --play
python3 scripts/tutor_tts.py --lang it "Ciao! Come è andato il tuo fine settimana?" --voice elsa --play
python3 scripts/tutor_tts.py --list-voices

# Build a hands-free 4-beat Duet drill (.duet.json + listen-only .m4a)
python3 scripts/duet_drill.py build drill_spec.json --lang nl --workers 3
python3 scripts/duet_drill.py build italian_spec.json --lang it --workers 3
python3 scripts/duet_drill.py serve   # test docs/duet/ locally on http://127.0.0.1:8787/
```

### Anki Sync (`scripts/anki_sync.py`)
```bash
python3 scripts/anki_sync.py --lang nl status
python3 scripts/anki_sync.py --lang nl validate
python3 scripts/anki_sync.py --lang nl setup-multicontext
python3 scripts/anki_sync.py --lang nl push road_to_B1/nl/anki/pilot_multicontext.csv --dry-run
python3 scripts/anki_sync.py --lang nl push road_to_B1/nl/anki/pilot_multicontext.csv
python3 scripts/anki_sync.py --lang nl inspect --sync --by-tag --struggling
python3 scripts/anki_sync.py --lang it validate   # any other language folder
```

### Automated Tests (`tests/test_suite.py`)
```bash
python3 -m unittest discover -s tests -v
```
