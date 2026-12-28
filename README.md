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

## Run for development

Use Node.js 22.x, Python 3.12+, and the recommended VS Code extensions. If
VS Code was open during installation, restart it so its terminals pick up the
updated PATH.
In the VS Code terminal, install the frontend and backend dependencies:

```sh
npm install
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r api/requirements.txt
```

Open **Run and Debug** and choose **Full stack: Angular + FastAPI**, then press
F5. VS Code starts the API debugger, starts Angular, and opens the site in Edge.
Breakpoints in the backend can be set directly in `api/main.py`; frontend
breakpoints can be set in `client/src`.

To run either side on its own, choose **FastAPI: debug** or **Angular: launch in
Edge**. The Angular dev server proxies `/api` requests to FastAPI on port 8000.

If you prefer separate terminals, run `npm start` and
`.\.venv\Scripts\python.exe -m uvicorn api.main:app --reload --port 8000`.
