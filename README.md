# American Tree Care workspace

This workspace contains an Angular frontend and a Python FastAPI backend.

## Run with Docker

From the repository root, run:

```sh
docker compose up --build
```

Open [http://localhost:8080](http://localhost:8080). The Angular site is served by
Nginx, which forwards `/api` requests to FastAPI.

## Deploy with Google Cloud Build

Enable the Cloud Build, Artifact Registry, and Cloud Run APIs, then create the
Artifact Registry repository once:

```sh
gcloud artifacts repositories create containers \
  --repository-format=docker \
  --location=us-central1
```

Grant the Cloud Build service account the `roles/artifactregistry.writer`,
`roles/run.admin`, and `roles/iam.serviceAccountUser` roles so it can upload
images and deploy both public Cloud Run services. Then submit this repository:

```sh
gcloud builds submit --config cloudbuild.yaml
```

The build publishes the API and Angular images, deploys the API service, then
deploys the frontend with its `/api` proxy pointed at that service. The default
region and service names are in `cloudbuild.yaml`.
See [DEPLOYMENT.md](./DEPLOYMENT.md) for the full repeatable deployment and
verification process.

## Gallery management

For adding gallery photos and their quote/attribution sidecars, see
[GALLERY.md](./GALLERY.md).

## Contact form storage and protection

The contact form stores submissions in Firestore and photos in a private Cloud
Storage bucket named `<project-id>-contact-uploads`. The bucket must have
uniform bucket-level access and public access prevention enabled. The API
accepts up to 3 JPG, PNG, or WebP photos (5 MB each), limits each request to
16 MB, and caps the API service at 20 Cloud Run instances. A hidden honeypot
rejects simple bots, and each email address is limited to 3 submissions per
hour. Expired rate-limit records are eligible for Firestore TTL cleanup.

Customer records are upserted in the `customers` collection by normalized
email. Each record has an integer `id` allocated with a Firestore transaction
and a server `created_at` timestamp set only on its first insert. Every request
is retained separately in `contactSubmissions`; resized photo metadata is
stored in `customerPhotos`, while image bytes remain in the private bucket.
Images are orientation-corrected and limited to 1600 pixels on the longest
edge. JPEG and WebP images are compressed at quality 82; PNG images are
optimized. Only processed images are kept and attached to email.

The API emails the request and processed photos to
`rob@americantreecareco.com` over SMTP with STARTTLS. Configure `SMTP_HOST`,
`SMTP_USERNAME`, and optionally `SMTP_PORT` (defaults to 587) and `SMTP_FROM`.
Supply `SMTP_PASSWORD` through Secret Manager; never commit it to the
repository. If email delivery fails after the request is stored, the API keeps
the records, marks `email_status` as failed, logs the failure, and tells the
submitter the request was saved but the email was not sent.

The API is Python/FastAPI, so it uses Python's standard `logging` module rather
than NLog (a .NET logger). Operational logs include submission IDs and status,
not customer details or image contents; Cloud Run collects container logs.

These safeguards reduce automated submissions; they are not a hard spending
cap. The Cloud Run instance cap limits compute, but it does not cap Firestore
or Cloud Storage usage. Budget alerts do not stop usage.
Submissions and photos are private and remain stored until manually deleted.
There is no public endpoint for reading them. Without a CAPTCHA, bots that
rotate email addresses can still submit; Turnstile can be added later.

Before deploying the form:

1. Enable the Firestore and Cloud Storage APIs. Create the Firestore native
   database in `us-central1` and the private upload bucket:

   ```powershell
   $project = gcloud config get-value project
   $bucket = "$($project)-contact-uploads"
   gcloud services enable firestore.googleapis.com storage.googleapis.com --project $project
   gcloud firestore databases create --location us-central1 --type firestore-native --project $project
   gcloud storage buckets create "gs://$bucket" --location us-central1 --uniform-bucket-level-access --public-access-prevention --project $project
   gcloud firestore fields ttls update expires_at --collection-group=contactSubmissionRateLimits --database="(default)" --enable-ttl --project $project
   ```

2. Grant the Cloud Run API service account `roles/datastore.user` on the
   project and `roles/storage.objectAdmin` on this bucket only. Keep the bucket
   private.
3. Deploy with Cloud Build. The deployment config sets the bucket name and
   preserves the current 20-instance API cap. Submissions can then be reviewed
   in the Firestore and Cloud Storage consoles.

## Run for development

Use Node.js 22.x, Python 3.12+, and the recommended VS Code extensions. If
VS Code was open during installation, restart it so its terminals pick up the
updated PATH.
In the VS Code terminal, install the frontend and backend dependencies:

```sh
npm install
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r api/requirements-dev.txt
```

Open **Run and Debug** and choose **Full stack: Angular + FastAPI**, then press
F5. VS Code starts the API debugger, starts Angular, and opens the site in Edge.
Breakpoints in the backend can be set directly in `api/main.py`; frontend
breakpoints can be set in `client/src`.

To run either side on its own, choose **FastAPI: debug** or **Angular: launch in
Edge**. The Angular dev server proxies `/api` requests to FastAPI on port 8001.

If you prefer separate terminals, run `npm start` and
`.\.venv\Scripts\python.exe -m uvicorn api.main:app --env-file .env --reload --port 8001`.

Run the API tests with:

```powershell
.\.venv\Scripts\python.exe -m unittest api.test_main
```
