# Setup Guide (Agent-First Onboarding)

> **For AI coding agents (Antigravity, Claude Code, OpenCode, Codex, etc.):**
> Read this guide and walk the user through setting up **Personalized Language Tutor** interactively, step by step. Only configure the components the user wants—this system is a buffet, not an all-or-nothing stack.

---

## Step 0 — Create From Template & Open in Your Agent

If the user has not created their own copy yet, have them:
1. Click **[Use this template](https://github.com/eduardobonet/personal-language-tutor/generate)** on GitHub to create a clean personal repository (public or private) and **clone** it locally.
2. Open the cloned repository in their preferred AI coding agent (**Antigravity**, **Claude Code**, **OpenCode**, **Codex**, etc.).
3. Tell the agent:
   > *"Read `SETUP.md` and walk me through setting up Personalized Language Tutor."*

*(Note: `AGENTS.md` and `.agents/skills/` are already configured in the repo. If your agent looks for `CLAUDE.md` or another rules filename, create a symlink or short pointer to `AGENTS.md`.)*

---

## Step 1 — Gather User Preferences (Ask First)

Ask the user these 4 quick questions before creating files:
1. **Learner name & target language(s):** Which language are you starting with (e.g., `nl` Dutch, `it` Italian, `es` Spanish, `fr` French, `de` German) and your current → target level (e.g., `A2 → B1`)?
2. **Primary goal:** What matters most right now (e.g., conversational fluency for daily life/work, augmenting weekly IRL tutor lessons, exam prep)?
3. **Buffet selection — which paths do you want enabled today?**
   - [ ] **Structured Worksheets & Overviews** (`.docx`, 100% target language, worked → faded → interleaved)
   - [ ] **Learnable Topic Tracker** (`qmatrix.xlsx` in Google Sheets / Excel)
   - [ ] **Multi-Context Anki** (FSRS flashcards synced via AnkiConnect)
   - [ ] **Hands-Free Spoken Duet PWA** (4-beat audio drills on mobile + Google Drive auto-upload)
   - [ ] **Live Voice Briefs & Neural TTS Shadowing** (`edge-tts`)
4. **Google Drive sync:** Do you want `road_to_B1/` synced to Google Drive for Desktop so worksheets, tracker spreadsheets, and Duet drills work on your phone/tablet?

---

## Step 2 — Initialize Your Language Workspace (`road_to_B1/<lang>/`)

`road_to_B1/` is **gitignored** so personal notes, PDFs, audio, and progress stay private (and optionally sync via Google Drive) while Git stays clean with only reusable tooling.

1. Create the language folder structure (replace `<lang>` with ISO code like `nl`, `it`, `es`):
   ```bash
   mkdir -p road_to_B1/<lang>/{les01/oefeningen,checkpoints,audio/{drills,inbox,tutor},anki}
   ```
2. Create `road_to_B1/<lang>/anki/config.json` (set `"deck"` to the target language name, e.g. `"Italian"`):
   ```json
   {
     "ankiconnect_url": "http://127.0.0.1:8765",
     "deck": "<LanguageName>",
     "notetype": "Cloze",
     "auto_sync_ankiweb": true
   }
   ```
3. Create `road_to_B1/<lang>/anki/manifest.json`:
   ```json
   {
     "version": 1,
     "sets": {}
   }
   ```
4. Initialize `road_to_B1/<lang>/index.docx` using `scripts/docx_tools.py write`:
   - Include a **Lesson Log** table, **Sub-Skill Mastery** table, **Held-Out Checkpoints** table, and **Watchlist & Recurring Traps** section.
5. Initialize `road_to_B1/<lang>/qmatrix.xlsx` (**Learnable Topic Tracker**) using `scripts/sheet_tools.py write`:
   - Create the 5 standard tabs (`Tier 1 - Active KCs`, `KC Trend (Matrix)`, `KC History (By Date)`, `Tier 2 - B1 Roadmap`, `Audit History`) seeded with 6–12 high-impact Tier 1 conversational topics and 5–7 Tier 2 fluency topics tailored to `<lang>`.
6. Update `AGENTS.md`:
   - Set the learner's name, default `--lang <lang>`, and confirm/add the language profile under `## Language Profiles`.
7. *(Optional — Google Drive Sync)* Have the user open **Google Drive for Desktop → Preferences → My Mac / Computer → Add folder** and select `road_to_B1/`.

---

## Step 3 — Enable Selected Buffet Components

Run **only** the subsections the user opted into in Step 1:

### A. Anki + AnkiConnect (Multi-Context & Cloze Cards)
1. Have the user open **Anki Desktop** → **Tools → Add-ons → Get Add-ons...** → enter code **`2055492159`** (AnkiConnect) → click **OK** → fully quit and reopen Anki.
2. Verify connection and install the rotating-sentence Multi-Context note type:
   ```bash
   python3 scripts/anki_sync.py --lang <lang> status
   python3 scripts/anki_sync.py --lang <lang> setup-multicontext
   ```

### B. Neural TTS (`edge-tts`) for Shadowing & Duet Drills
```bash
python3 -m venv .venv
.venv/bin/pip install edge-tts
python3 scripts/tutor_tts.py --list-voices
```
*(Offline fallback to macOS `say` works automatically if `.venv/bin/edge-tts` is absent or offline.)*

### C. Hands-Free Spoken Duet PWA (GitHub Pages + Google Drive OAuth)
`docs/duet/index.html` is a static, zero-backend PWA that reads `.duet.json` drills from `road_to_B1/<lang>/audio/drills/` and uploads recorded audio sessions (`.m4a`/`.ogg`/`.webm`) to `road_to_B1/<lang>/audio/inbox/`.

1. **Enable GitHub Pages** in the user's new repository (`Settings → Pages → Build and deployment`; note GitHub Free requires a public repo for GitHub Pages):
   - Source: `Deploy from a branch` · Branch: `main` · Folder: `/docs` → **Save**.
   - Live overview page: `https://<username>.github.io/<repo>/`
   - Live Duet PWA: `https://<username>.github.io/<repo>/duet/`
2. **Create a private OAuth Web Client ID** in [Google Cloud Console](https://console.cloud.google.com/):
   - Create/select a personal project → **APIs & Services → Library** → enable **Google Drive API**.
   - **Google Auth Platform → Audience** (OAuth consent screen):
     - User type: **External**
     - Keep Publishing status in **`Testing`** mode *(do NOT publish—Testing mode requires zero Google verification)*.
     - Under **Test users**, add the user's exact Gmail address and **Save**.
   - **Google Auth Platform → Clients → Create Client → Web application**:
     - Add Authorized JavaScript origin: `https://<username>.github.io` (and optionally `http://127.0.0.1:8787` for local `duet_drill.py serve`).
     - Copy the generated **Client ID** (`....apps.googleusercontent.com`; no Client Secret is needed).
3. **Connect on mobile Chrome**:
   - Open `https://<username>.github.io/<repo>/<lang>?client_id=<CLIENT_ID>` once (saves Client ID in `localStorage` and strips it from the URL; language is selected directly from the URL).
   - Tap **Sign in to Google Drive** → install via **⋮ → Add to Home screen**.

### D. Automatic Worksheet Review via Google Cloud Run + Vertex AI Gemini (Optional)
`cloud_grader/` deploys a tiny scale-to-zero Python service to **Cloud Run** that grades submitted single-file worksheets with **Vertex AI (`gemini-3.8-flash` on `global`)** using Cloud Run's built-in service account (zero API keys in the browser), writes feedback directly back into `<id>.md`, and updates `qmatrix.xlsx` + `tracker.json` on Drive.

```bash
# 1. Enable APIs & grant Vertex AI access to the default Cloud Run service account
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com aiplatform.googleapis.com --project <PROJECT_ID>
gcloud artifacts repositories create grader --repository-format=docker --location=europe-west4 --project <PROJECT_ID>
gcloud projects add-iam-policy-binding <PROJECT_ID> \
  --member="serviceAccount:<PROJECT_NUMBER>-compute@developer.gserviceaccount.com" \
  --role="roles/aiplatform.user"

# 2. Build and deploy (locked strictly to ALLOWED_EMAILS via the caller's Drive Bearer token)
gcloud builds submit --config cloud_grader/cloudbuild.yaml \
  --substitutions=_IMAGE=europe-west4-docker.pkg.dev/<PROJECT_ID>/grader/tutor-grader:latest \
  --project <PROJECT_ID> .
gcloud run deploy tutor-grader \
  --image europe-west4-docker.pkg.dev/<PROJECT_ID>/grader/tutor-grader:latest \
  --region europe-west4 --allow-unauthenticated --memory 256Mi --min-instances 0 --max-instances 2 --timeout 120 \
  --set-env-vars "GCP_PROJECT=<PROJECT_ID>,VERTEX_LOCATION=global,GEMINI_MODEL=gemini-3.8-flash,ALLOWED_EMAILS=<YOUR_GMAIL>,ALLOWED_ORIGINS=https://<username>.github.io" \
  --project <PROJECT_ID>
```
Then paste the Cloud Run URL into **Setup ID → Auto-Review Cloud Run URL** in the PWA (or pass `?grader_url=<URL>` once). For the full copy-paste setup guide (including project creation, billing linking, verification, re-deploying, and troubleshooting), see [`cloud_grader/README.md`](cloud_grader/README.md).

---

## Step 4 — Verify Installation

Run the automated checks:
```bash
python3 -m unittest discover -s tests -v
python3 scripts/anki_sync.py --lang <lang> validate
python3 scripts/docx_tools.py check road_to_B1
python3 scripts/sheet_tools.py check road_to_B1
```

---

## Step 5 — Run Your First Lesson

Have the user drop their latest tutor lesson notes/PDF (or textbook chapter) into `road_to_B1/<lang>/les01/`, then invoke the **`process-lesson`** workflow:
- Generates a structured lesson overview (`overzicht_YYYY-MM-DD.docx`)
- Builds a 100% target-language worksheet (`oefeningen/*.docx`) with hidden Answer Key
- Generates a weekly Live Voice conversation brief (`live_voice_prompt.docx`)
- Creates & validates Anki Multi-Context / Cloze cards (`anki/*.csv`)
- Optionally builds a 12–14 item hands-free Spoken Duet drill (`audio/drills/Duet_1.duet.json`)

After practice, use **`verify-answers`** for anti-spoiler light-hint grading and **`sync-qmatrix`** to update the **Learnable Topic Tracker**!
