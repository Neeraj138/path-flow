# Step 5 — PathFlow slide workstation

With the [Step 4C API](STEP_04C_ASYNC_BACKEND.md) running, use `cd frontend && npm ci && npm run dev` and open http://localhost:5173. Vite proxies /api to 127.0.0.1:8000 for development and preview. Run `npm run build` for type checking and the static dist bundle. Serve /api on the same origin in production, or set VITE_API_BASE_URL at build time and allow that frontend origin in FastAPI CORS.

## Data flow

- [App](../frontend/src/main.tsx) reads the full jobs list, whose entries match the detail endpoint. The newest completed slide is selected initially. A refresh button discovers external submissions. While any job is active, a cancellable 1.5-second polling loop updates the queue and selected case.
- [New analysis](../frontend/src/Analysis.tsx) submits JSON for the public sample or multipart form data with a file and JSON-encoded patient_metadata. A 202 response selects the returned job_id. Modal sends tiles to a paid remote worker. Use public test slides and synthetic metadata in this local demo.
- [Report](../frontend/src/Report.tsx) shows the untrained demo score, context, QC and stage durations. Bars scale to the longest reported stage. Warm cache status comes from event metadata. The audit tab presents provenance and chronological events in local time.

## Image coordinates

[Viewer](../frontend/src/Viewer.tsx) opens the selected DZI with OpenSeadragon. On open, animation, update-viewport and resize, each level-0 rectangle passes through imageToViewportRectangle(x, y, width, height), then viewportToViewerElementRectangle. The resulting rectangle is in CSS pixels relative to the viewer. One pointer-transparent overlay canvas uses a backing size of round(CSS size × devicePixelRatio). Scaling its drawing context by the backing-to-CSS size ratios keeps the rectangles aligned without scaling coordinates twice.

Heatmap colors span the selected slide's minimum and maximum attention. Click inspection converts viewer pixels with pointFromPixel(position, true) then viewportToImageCoordinates. A tile contains points in [x, x + width) × [y, y + height). The API provides ordered tiles without identifiers, so tile numbers start at 1 in payload order. The raw weight remains unchanged. Dragging pans without selecting a tile. Changing slides destroys the old viewer and removes the resize listener, including during StrictMode remounts.
