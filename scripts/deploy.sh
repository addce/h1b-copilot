#!/usr/bin/env bash
# Put the website online with Google Cloud Run:  make deploy
# Safe to run again: the first run sets everything up, later runs only publish the new version.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/cloud_env.sh

SERVICE=h1b-copilot
REGION=${REGION:-us-central1}
: "${NEON_RO_PASSWORD:?Run make cloud-db first.}"
: "${WEB_GOOGLE_API_KEY:?Run make web-key first.}"

project=$(gcloud config get-value project 2> /dev/null)
if [ -z "$project" ]; then
    echo "No Google Cloud project is selected. Run: gcloud config set project PROJECT_ID" >&2
    exit 1
fi
echo "Project: $project   Account: $(gcloud config get-value account 2> /dev/null)"

echo "1/4  Turning on the Google Cloud services"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
    secretmanager.googleapis.com --quiet

echo "2/4  Storing the two passwords in Secret Manager"
# The website runs as its own account. All it may do is read these two secrets.
runner="h1b-web@$project.iam.gserviceaccount.com"
if ! gcloud iam service-accounts describe "$runner" > /dev/null 2>&1; then
    gcloud iam service-accounts create h1b-web --display-name "H-1B Copilot website" --quiet
    sleep 10   # a new account takes a moment to exist everywhere
fi
store() {
    if ! gcloud secrets describe "$1" > /dev/null 2>&1; then
        gcloud secrets create "$1" --replication-policy automatic --quiet
    fi
    if [ "$(gcloud secrets versions access latest --secret "$1" 2> /dev/null || true)" != "$2" ]; then
        printf %s "$2" | gcloud secrets versions add "$1" --data-file=- --quiet
    fi
    gcloud secrets add-iam-policy-binding "$1" --member "serviceAccount:$runner" \
        --role roles/secretmanager.secretAccessor --quiet > /dev/null
}
store gemini-api-key "$WEB_GOOGLE_API_KEY"
store db-password "$NEON_RO_PASSWORD"

echo "3/4  Building and publishing (the first time takes several minutes)"
builder="$(gcloud projects describe "$project" --format 'value(projectNumber)')-compute@developer.gserviceaccount.com"
if ! gcloud projects get-iam-policy "$project" --flatten bindings --format 'value(bindings.role)' \
        --filter "bindings.members:$builder" | grep -q "roles/run.builder"; then
    gcloud projects add-iam-policy-binding "$project" --member "serviceAccount:$builder" \
        --role roles/run.builder --condition None --quiet > /dev/null
    echo "     Waiting 2 minutes for the new build permission"
    sleep 120
fi
# One instance at most: it caps the bill, and the visitor limits in api/limits.py count per instance.
gcloud run deploy "$SERVICE" --source . --region "$REGION" --service-account "$runner" --quiet \
    --allow-unauthenticated --max-instances 1 --concurrency 20 --cpu 1 --memory 512Mi --cpu-boost --timeout 60 \
    --set-secrets GOOGLE_API_KEY=gemini-api-key:latest,AGENT_RO_PASSWORD=db-password:latest \
    --set-env-vars "DB_HOST=$CLOUD_HOST,POSTGRES_DB=$CLOUD_DB,ASK_LIMIT_PER_HOUR=20,ASK_LIMIT_PER_DAY=300"

echo "4/4  Testing the website"
url=$(gcloud run services describe "$SERVICE" --region "$REGION" --format 'value(status.url)')
curl -sS --max-time 60 "$url/api/health"
echo
echo "ONLINE: $url"
