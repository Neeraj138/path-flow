# Step 5H · Clinical and developer modes

Clinical Mode is the default workstation layout and submission policy. PathFlow remains a research demo with an untrained head. The mode does not establish clinical validity or provide authentication.

After building the updated image once, switch the API policy from the repository root without rebuilding.

```sh
PATHFLOW_DEV_MODE=true docker compose up -d
# Return to full-slide submissions on the configured backend
PATHFLOW_DEV_MODE=false docker compose up -d
```

The API reads PATHFLOW_DEFAULT_BACKEND at startup. It defaults to onnx_cpu and also accepts local_cpu or modal_gpu. Choosing modal_gpu sends tiles to Modal and may incur charges. GET /api/config returns dev_mode, default_backend and allow_partial_scans. Clinical mode rejects non-null caps and different backends with HTTP 400 before persisting uploads or jobs. The same checks apply to JSON and multipart requests.

The workstation refreshes config on load, focus and analysis dialog changes. Reload after switching modes. In clinical mode, timing and image measurements live in Audit trail. Historical partial scans remain labeled. In dev mode, expand Developer & Testing to override inference settings. VITE_DEV_MODE=true npm run dev in frontend previews the developer layout locally. A clinical or unavailable API keeps overrides disabled and out of both request formats.

## Verification

Run each check against the matching running API. Both create an actual sample job.

```sh
.venv/bin/python scripts/verify_stack.py --mode clinical
.venv/bin/python scripts/verify_stack.py --mode dev
```

The clinical check expects the standard ONNX default. The developer check selects a different CPU backend from the configured default. During verification, a local_cpu default with an onnx_cpu override completed 64 tiles with partial coverage. Restoring clinical defaults completed 91 of 91 tiles. Both request formats rejected caps and backend overrides in clinical mode.
