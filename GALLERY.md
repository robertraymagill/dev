# Gallery photos, blurbs, and attribution

The Gallery page reads JPG, JPEG, PNG, and WebP files from `images/gallery/`.
For each photo, a same-named JSON sidecar supplies its description and wording.
For example, `sample-tree.jpg` uses `sample-tree.json`:

```json
{
  "alt": "An arborist pruning a mature tree.",
  "quote": "The tree looks wonderful.",
  "attribution": "Customer Name",
  "listed": true,
  "order": 0
}
```

The description, quote, and attribution may be `null` until they're ready.
`listed` defaults to `true`; the editor sets it to `false` when an item is
removed from the public listing. `order` is assigned by the editor when an item
is activated; older sidecars without an order keep the existing filename order
until the item is activated again. The existing Raul Hernandez quote remains
in the gallery without a photo until one is added. Newly uploaded and relisted
items are appended to the public gallery, and the editor shows active items in
that same order before the Add a photo form and unlisted items.

## Local development

Put photos and sidecars in `images/gallery/`. The API scans the folder when it
serves `/api/site`, so local additions appear without rebuilding the frontend.
The gallery shows one item at a time on phones, two on medium screens, and up
to three on wide screens. It fades between groups every seven seconds while
the Gallery tab is open. Swipe left or right to move between groups; blue
pagination dots also select a group and highlight the current group.

The footer shows **Manage gallery** only after admin access is verified. Other
visitors see a generic **Admin sign in** button; it does not grant access.
Google sign-in is required both locally and in production. The API validates
the Google token and restricts access server-side to `GALLERY_ADMIN_EMAIL`,
which defaults to `rob@americantreecareco.com`. A previously issued token is
checked silently on page load; a fresh browser session must use **Continue with
Google**.

For local sign-in, configure `GOOGLE_CLIENT_ID` in the environment used to
launch VS Code. The FastAPI debug configuration also loads a workspace-root
`.env` file; add `GOOGLE_CLIENT_ID=your-web-client-id.apps.googleusercontent.com`
there. The `.env` file is ignored by Git. The OAuth Web client must include
`http://localhost:4200` as an authorized JavaScript origin. Choose **FastAPI:
debug** or **Full stack: Angular + FastAPI** in VS Code.

The Services page has a **Manage services** link after admin access is
verified. Changes save locally to `api/services.json`, or to
`site-services.json` in the configured gallery bucket on the deployed site.
The public page reads the saved text from `/api/site`.

For a manual local API start, set the same development options in PowerShell:

```powershell
$env:GOOGLE_CLIENT_ID = "your-web-client-id.apps.googleusercontent.com"
$env:GALLERY_BUCKET = ""
.\.venv\Scripts\python.exe -m uvicorn api.main:app --env-file .env --reload --host 127.0.0.1 --port 8001
```

The editor accepts supported image files up to 25 MB, including HEIC, and
automatically resizes and converts them to WebP files no larger than 500 KB.
The selected photo previews alongside its blurb and attribution before save.
The editor can add a photo, attach one to Raul's existing quote, replace a
photo, and edit each listing's blurb or attribution. **Remove from gallery**
only hides the item; its image and sidecar remain available to list again.
**Delete image permanently** removes the image and its wording sidecar.
Gallery images are served by the API and excluded from the Angular development
asset watcher, so adding a photo does not reload the editor mid-entry.

## Cloud Run setup

Deployed photos and sidecars live in a private bucket named
`<project-id>-gallery-media`. Before deploying the gallery changes:

1. Enable Cloud Storage and create the bucket with uniform bucket-level access
   and public access prevention:

   ```powershell
   $project = gcloud config get-value project
   $galleryBucket = "$($project)-gallery-media"
   gcloud services enable storage.googleapis.com --project $project
   gcloud storage buckets create "gs://$galleryBucket" --location us-central1 --uniform-bucket-level-access --public-access-prevention --project $project
   ```

   If the bucket already exists, do not recreate it.
2. Grant `roles/storage.objectAdmin` on this bucket to the Cloud Build service
   account (to copy repository photos during deployment) and the Cloud Run API
   service account (to read and update gallery photos and sidecars). Keep these
   grants scoped to this bucket. The API's service account is shown by:

   ```powershell
   gcloud run services describe atc-api --region us-central1 --project $project --format "value(spec.template.spec.serviceAccountName)"
   ```

   If the service has not been deployed yet, its default runtime identity is
   the project's Compute Engine default service account.
3. Create a Google OAuth **Web application** client ID. Add the local origin
   `http://localhost:4200` and the deployed website's HTTPS origin (and custom
   domain, if used) to its authorized JavaScript origins. The client ID is
   public configuration, not a client secret.
4. Supply that client ID as the `_GOOGLE_CLIENT_ID` Cloud Build substitution
   when deploying. The build copies the repository's gallery files into the
   private bucket. After deployment, uploads and wording changes made in the
   editor are saved there immediately and do not require another deployment.

The API serves gallery photos through the public website while the storage
bucket itself remains private. Newly uploaded items are retained across Cloud
Run revisions. Removing an item from the listing leaves its image and sidecar
in the bucket; hidden items can be listed again from the editor. Permanent
deletion removes both the image and its sidecar from the bucket.
