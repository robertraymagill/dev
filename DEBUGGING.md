# Debug the site locally

1. Save your changes with **Ctrl+S**.
2. Put your OAuth Web client ID in the workspace-root `.env` file as
   `GOOGLE_CLIENT_ID=...`. This file is ignored by Git. The client must have
   `http://localhost:4200` authorized as a JavaScript origin.
3. Open **Run and Debug** with **Ctrl+Shift+D**.
4. Select **Full stack: Angular + FastAPI** and press **F5**.
   - The Angular site opens at `http://localhost:4200`.
   - FastAPI listens on `127.0.0.1:8001`; the Angular proxy targets that address.
5. Wait for the FastAPI terminal to report that Uvicorn is listening on `127.0.0.1:8001`.
6. Save your changes. Angular files hot-reload; Uvicorn watches Python files and reloads the API automatically. Then hard-refresh the VS Code browser tab with **Ctrl+Shift+R**.
7. To keep the browser in phone mode, turn on **Mobile Emulation**, choose **Apply Preset...**, and select **iPhone 15 Pro** (393 × 852, DPR 3).

## Change the Services text

The API serves `SITE_CONTENT.services` from `api/main.py`. The frontend uses `DEFAULT_SITE_CONTENT.services` from `client/src/app/site-content.ts` only if the API is unavailable. The API value is authoritative while debugging; the red API-unavailable message means the page is showing fallback content instead.

## Check that the update loaded

- Open `http://127.0.0.1:8001/api/health`; it should return `{"status":"ok"}`.
1
- Open `http://localhost:4200/api/site`; its `services` value should match your latest copy.
- In the VS Code browser tab, confirm the red **Site content API is unavailable** message is gone.
- The navigation should show **Contact**, **Services**, and **Gallery**. **Services** should include the tree-service text and th-certified-arborist service-area text.

If the API-unavailable message remains, start **FastAPI: debug** and wait for Uvicorn to report that it is listening before refreshing. If you just changed `.vscode/launch.json`, restart the debug session once to load its new `--reload` setting.

Local debugging does not deploy changes to the public site; deployment is a separate step.
