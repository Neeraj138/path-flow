# Step 5B — Workstation themes

The Vite app uses shadcn/ui components in frontend/src/components/ui with Radix primitives, Tailwind CSS and locally served Inter. Theme variables in style.css feed both the workstation and the shadcn color tokens in theme.css.

First load uses the system color preference. The sun or moon button saves an override in localStorage under pathflow-theme. Theme changes leave the slide image, zoom, tile selection and heatmap palette unchanged.

Completed cases use a level 7 Deep Zoom preview. Open a case to view its original tissue colors. Enable Heatmap to reveal the opacity slider. Focus mode hides both sidebars until Escape or the restore button is pressed.
