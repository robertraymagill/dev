# Deploying to Google Cloud Run

This repository deploys the FastAPI API and Angular site as separate Cloud Run
services. Run commands from the repository root.

## One-time setup

1. Install and authenticate the Google Cloud CLI, select the intended project,
   and verify it before deploying:

   ```powershell
   gcloud auth login
   gcloud config set project YOUR_PROJECT_ID
   gcloud config get-value project
   ```

2. Enable Cloud Build, Artifact Registry, and Cloud Run:

   ```powershell
   $project = gcloud config get-value project
   gcloud services enable cloudbuild.googleapis.com artifactregistry.googleapis.com run.googleapis.com --project $project
   ```

3. Create the `containers` Artifact Registry repository in `us-central1` once:

   ```powershell
   gcloud artifacts repositories create containers --repository-format=docker --location=us-central1 --project $project
   ```

   If it already exists, skip this command.

4. Grant the Cloud Build service account `roles/artifactregistry.writer`,
   `roles/run.admin`, and `roles/iam.serviceAccountUser`. For the contact form,
   also complete the Firestore, private bucket, API service-account, and SMTP
Secret Manager setup in the [README](./README.md#contact-form-storage-and-protection).
Before deploying gallery changes, complete the private gallery-bucket,
storage IAM, and Google OAuth setup in [GALLERY.md](./GALLERY.md#cloud-run-setup).

## Each deployment

1. Confirm the selected project is correct and review the changes being
   deployed. Run the focused checks:

   ```powershell
   npm run build
   .\.venv\Scripts\python.exe -m unittest api.test_main
   ```

2. Submit the repository from its root:

   ```powershell
   $project = gcloud config get-value project
   $clientId = Read-Host "Google OAuth Web client ID"
   gcloud builds submit --config cloudbuild.yaml --substitutions="_GOOGLE_CLIENT_ID=$clientId" --project $project
   ```

   Cloud Build builds and pushes both images, deploys the API service
   (`atc-api`), reads its URL, and deploys the website (`atc-site`) with its
   `/api` proxy configured to use that API. It also syncs the repository's
   gallery photos and metadata to the private gallery bucket. The OAuth Web
   client ID is required for the admin editor to sign in. The region, image
   repository, and service names are defined in `cloudbuild.yaml`.

3. Wait for the build to finish successfully. Keep the build ID from its output
   to inspect logs if needed:

   ```powershell
   gcloud builds log BUILD_ID --project $project
   ```

## Verify the deployment

Query the deployed services and site content:

```powershell
$region = "us-central1"
$apiUrl = gcloud run services describe atc-api --region $region --project $project --format "value(status.url)"
$webUrl = gcloud run services describe atc-site --region $region --project $project --format "value(status.url)"
Invoke-RestMethod "$apiUrl/api/health"
$site = Invoke-RestMethod "$webUrl/api/site"
$site.tabs | ForEach-Object { "$($_.id): $($_.label)" }
$site.services
$site.gallery
```

Confirm the API health response is `status: ok`, the content is the intended
version, and the website loads without the API-unavailable message. A successful
local debug session does not deploy changes to Cloud Run.

## Roll back

If a deployment is unhealthy, list ready revisions and route traffic back to
the previous known-good revision for each service:

```powershell
gcloud run revisions list --service atc-api --region us-central1 --project $project
gcloud run revisions list --service atc-site --region us-central1 --project $project
gcloud run services update-traffic atc-api --to-revisions PREVIOUS_API_REVISION=100 --region us-central1 --project $project
gcloud run services update-traffic atc-site --to-revisions PREVIOUS_WEB_REVISION=100 --region us-central1 --project $project
```
