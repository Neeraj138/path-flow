# Step 5E — Slide review workspace

The interface adapts the [shadcn sidebar blocks](https://ui.shadcn.com/blocks/sidebar) and [command palette](https://ui.shadcn.com/docs/components/command) to the review workflow. A persistent header keeps search and new analysis accessible. The collapsible tray groups processing, completed, rejected and failed jobs. On narrow screens the tray opens over the viewer and closes on selection.

- Press Ctrl+K or Command+K to find a case, patient, filename, job or action. J and K move through the visible tray. The keyboard button lists shortcuts.
- The viewer keeps magnification and layer controls together below the tissue. The map button opens OpenSeadragon's navigator for panning while zoomed. The scale uses horizontal MPP where available.
- The report shows a continuous demo score, inline QC flags, stage durations and clinical context. The audit tab retains the complete event trail.
- Tiles opens 12 level-0 crops at a time. Tile number is the initial order. Highest attention sorts by the raw demo weight, which can favor mostly blank margin tiles. Selecting a crop zooms to it and shows its coordinates and unrounded weight. Press 0 to return home.

No changes to job data, QC thresholds, model outputs or inference services.
