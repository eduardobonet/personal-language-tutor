# Cloud Run Auto-Grader (Vertex AI Gemini)

A lightweight, scale-to-zero Python service (`cloud_grader/`) deployed on **Google Cloud Run** that automatically grades single-file Markdown worksheets whenever you tap **Submit** in the PWA.

## How It Works

1. When you click **Submit Round N** in the PWA, it saves `status: submitted` to your single `.md` worksheet on Google Drive and calls `POST <CLOUD_RUN_URL>/review` with your existing Google Drive OAuth Bearer token.
2. Cloud Run verifies your token against Google Drive (`/drive/v3/about`) and rejects anyone whose email is not in `ALLOWED_EMAILS` (`401`/`403`).
3. It authenticates to **Vertex AI Gemini** using Cloud Run's built-in service account IAM (`roles/aiplatform.user`) — **zero API keys** in the browser or repository.
4. It grades open items in 100% target language:
   - **Round 1:** Calibrated anti-spoiler Level 1 pointer hints, leaving missed items open for Round 2 (`status: feedback`).
   - **Round 2:** Receives full Round 1 attempts + feedback for consistency, credits minor spelling typos, reveals final corrections on remaining misses, and opens a **Round 3 reinforcement box** so you can type the corrected sentence once (`status: feedback`).
   - **Round 3:** Verifies the reinforcement sentences and closes the worksheet cleanly (`status: done`, without inflating Round 1/2 retrieval scores in `qmatrix.xlsx`).
5. It deterministically rewrites the **same `.md` file** on Drive (preserving `:::answer-key ... :::` verbatim) and updates `road_to_B1/<lang>/qmatrix.xlsx` + `tracker.json` via `scripts/sheet_tools.py`.

---

## Prerequisites

- [Google Cloud CLI (`gcloud`)](https://cloud.google.com/sdk/docs/install) installed and logged into your personal Google account:
  ```bash
  gcloud auth login
  ```
- A personal Google Cloud Billing Account (Cloud Run stays within its always-free tier at `min-instances=0`; Vertex AI Gemini costs fractions of a cent per worksheet).
- Find your Billing Account ID:
  ```bash
  gcloud billing accounts list --account <YOUR_GMAIL>
  ```

---

## Step-by-Step Setup (Copy-Paste Ready)

Set your environment variables once (replace placeholders with your own values — note passing `--account "$GMAIL_ACCOUNT"` leaves any existing work `gcloud` default configuration untouched):

```bash
export GMAIL_ACCOUNT="your.email@gmail.com"
export PROJECT_ID="personal-language-tutor-yourinitials"   # must be globally unique
export BILLING_ACCOUNT_ID="XXXXXX-XXXXXX-XXXXXX"
export GITHUB_USERNAME="your-github-username"
export OAUTH_CLIENT_ID="1234567890-xxxx.apps.googleusercontent.com"  # optional: lock tokens to your Web Client ID
export CLOUD_RUN_REGION="europe-west4"                     # pick closest region (e.g., us-central1, europe-west4)
export VERTEX_LOCATION="global"                            # global endpoint supports latest Gemini models
export GEMINI_MODEL="gemini-3.8-flash"
export IMAGE_URI="${CLOUD_RUN_REGION}-docker.pkg.dev/${PROJECT_ID}/grader/tutor-grader:latest"
```

### 1. Create a Dedicated GCP Project & Link Billing

```bash
gcloud projects create "$PROJECT_ID" \
  --name="Personal Language Tutor" \
  --account "$GMAIL_ACCOUNT"

gcloud billing projects link "$PROJECT_ID" \
  --billing-account "$BILLING_ACCOUNT_ID" \
  --account "$GMAIL_ACCOUNT"
```

### 2. Enable Required Google Cloud APIs

```bash
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  aiplatform.googleapis.com \
  --project "$PROJECT_ID" \
  --account "$GMAIL_ACCOUNT"
```

### 3. Create the Artifact Registry Repo & Grant Vertex AI IAM Role

```bash
# Create Docker repository for container images
gcloud artifacts repositories create grader \
  --repository-format=docker \
  --location="$CLOUD_RUN_REGION" \
  --project "$PROJECT_ID" \
  --account "$GMAIL_ACCOUNT"

# Look up project number for the default Cloud Run Compute Engine service account
export PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" \
  --account "$GMAIL_ACCOUNT" \
  --format="value(projectNumber)")

# Grant Vertex AI invoke permission (no API keys needed!)
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role="roles/aiplatform.user" \
  --account "$GMAIL_ACCOUNT"
```

### 4. Build & Push the Container Image (from Repo Root)

Make sure you run this from the repository root (so `cloud_grader/Dockerfile` can bundle `scripts/sheet_tools.py`; `.gcloudignore` excludes `road_to_B1/`, `.venv/`, and `.git/`):

```bash
gcloud builds submit \
  --config cloud_grader/cloudbuild.yaml \
  --substitutions="_IMAGE=${IMAGE_URI}" \
  --project "$PROJECT_ID" \
  --account "$GMAIL_ACCOUNT" \
  .
```

### 5. Deploy to Cloud Run

`--allow-unauthenticated` lets browser CORS preflight (`OPTIONS`) and Drive Bearer-token `POST` requests reach the service; `app.py` strictly validates every request against `ALLOWED_EMAILS`.

```bash
gcloud run deploy tutor-grader \
  --image "$IMAGE_URI" \
  --region "$CLOUD_RUN_REGION" \
  --platform managed \
  --allow-unauthenticated \
  --memory 256Mi \
  --cpu 1 \
  --min-instances 0 \
  --max-instances 2 \
  --timeout 120 \
  --set-env-vars "GCP_PROJECT=${PROJECT_ID},VERTEX_LOCATION=${VERTEX_LOCATION},GEMINI_MODEL=${GEMINI_MODEL},ALLOWED_EMAILS=${GMAIL_ACCOUNT},ALLOWED_CLIENT_IDS=${OAUTH_CLIENT_ID},ALLOWED_ORIGINS=https://${GITHUB_USERNAME}.github.io" \
  --project "$PROJECT_ID" \
  --account "$GMAIL_ACCOUNT"
```

Copy the printed **Service URL** (e.g., `https://tutor-grader-xxxxxxxxxx.europe-west4.run.app`).

### 6. Verify the Deployment

```bash
export SERVICE_URL="https://tutor-grader-xxxxxxxxxx.${CLOUD_RUN_REGION}.run.app"

# 1. Health check (expect 200 OK with model & location)
curl -sS "${SERVICE_URL}/health"

# 2. Auth guard check (expect 401 Unauthorized)
curl -sS -i -X POST \
  -H "Origin: https://${GITHUB_USERNAME}.github.io" \
  -H "Content-Type: application/json" \
  -d '{}' \
  "${SERVICE_URL}/review"

# 3. CORS preflight check (expect 204 No Content with Access-Control-Allow-Origin)
curl -sS -i -X OPTIONS \
  -H "Origin: https://${GITHUB_USERNAME}.github.io" \
  -H "Access-Control-Request-Method: POST" \
  -H "Access-Control-Request-Headers: authorization,content-type" \
  "${SERVICE_URL}/review"
```

### 7. Connect the PWA

On each browser / phone where you use the PWA:
- Open **Setup ID** in the top bar → paste your `SERVICE_URL` into **Auto-Review Cloud Run URL** → click **Save URL** (stored in `localStorage`), **or**
- Visit `https://<GITHUB_USERNAME>.github.io/<REPO>/<lang>?grader_url=<SERVICE_URL>` once.

### 8. Add a Monthly Budget Alert (Recommended)

Guard against unexpected spend with a €5/month (or $5/month) GCP Budget Alert scoped specifically to this project:

```bash
gcloud services enable billingbudgets.googleapis.com \
  --project "$PROJECT_ID" \
  --account "$GMAIL_ACCOUNT"

gcloud billing budgets create \
  --billing-account "$BILLING_ACCOUNT_ID" \
  --billing-project "$PROJECT_ID" \
  --display-name "Personal Language Tutor Monthly Cap" \
  --filter-projects="projects/${PROJECT_NUMBER}" \
  --budget-amount=5EUR \
  --threshold-rule=percent=0.5 \
  --threshold-rule=percent=0.8 \
  --threshold-rule=percent=1.0 \
  --threshold-rule=percent=1.0,basis=forecasted-spend \
  --account "$GMAIL_ACCOUNT"
```

---

## Re-Deploying After Code Changes

Run Steps 4 and 5 again from the repository root:

```bash
gcloud builds submit --config cloud_grader/cloudbuild.yaml --substitutions="_IMAGE=${IMAGE_URI}" --project "$PROJECT_ID" --account "$GMAIL_ACCOUNT" .
gcloud run deploy tutor-grader --image "$IMAGE_URI" --region "$CLOUD_RUN_REGION" --project "$PROJECT_ID" --account "$GMAIL_ACCOUNT"
```

## Updating Env Vars Without Rebuilding

```bash
gcloud run services update tutor-grader \
  --region "$CLOUD_RUN_REGION" \
  --update-env-vars "GEMINI_MODEL=gemini-3.8-flash,VERTEX_LOCATION=global" \
  --project "$PROJECT_ID" \
  --account "$GMAIL_ACCOUNT"
```

## Viewing Logs & Troubleshooting

```bash
gcloud run services logs read tutor-grader \
  --region "$CLOUD_RUN_REGION" \
  --project "$PROJECT_ID" \
  --account "$GMAIL_ACCOUNT" \
  --limit 50
```

- **`404 Publisher model ... not found`:** Some newer Gemini models are served on Vertex AI's `global` endpoint rather than a regional endpoint. Set `VERTEX_LOCATION=global` (which routes to `https://aiplatform.googleapis.com/v1/...`).
- **`403 Account is not authorized`:** Confirm `ALLOWED_EMAILS` matches the exact Google account signed into Drive in the PWA.
- **Local unit tests (no GCP required):**
  ```bash
  python3 -m unittest tests.test_suite.TestCloudGrader -v
  ```
