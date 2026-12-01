# TRACE — Profile Setup & Customization Guide

This repository powers the **TRACE — A Developer in Motion** GitHub profile (`jrachit250-blip`).
Static editorial sections live in `README.md`, while live GitHub metrics and SVG diagrams are generated into `assets/light/`, `assets/dark/`, and `README.md` marker blocks (`<!-- TRACE_PROJECTS_START -->` and `<!-- TRACE_DYNAMIC_START -->`).

---

## 1. Setup (GitHub Actions)

1. Ensure the repository structure contains:
   - `.github/workflows/update-profile.yml`
   - `scripts/build.py`
   - `profile.json`
   - `README.md`
   - `assets/light/` and `assets/dark/`
2. In your GitHub repo: **Settings → Actions → General → Workflow permissions** → select **Read and write permissions** → **Save**.
3. Open the **Actions** tab → **Update profile** → **Run workflow** to trigger an immediate sync.
4. From then on, GitHub Actions runs automatically every 6 hours (`0 */6 * * *`) and on any push to `profile.json` or `scripts/build.py`.

To run locally:

```bash
python scripts/build.py
```

---

## 2. Adding or Removing Projects (`DESTINATIONS`)

Edit the `"projects"` array in `profile.json`:

```json
{
  "owner": "Aagam124",
  "repo": "Repo-Name",
  "title": "PROJECT TITLE",
  "stack": "Domain · Tech · Stack",
  "description": "Concise one-line technical description."
}
```

- **Add a project:** Append a new object to `"projects"`.
- **Remove a project:** Delete its object from `"projects"`.
- Commit and push `profile.json` (or run `python scripts/build.py` locally). `scripts/build.py` automatically updates the `<!-- TRACE_PROJECTS_START --> ... <!-- TRACE_PROJECTS_END -->` block in `README.md` and updates the destination endpoints on `trace.svg` (up to 4 endpoints shown on the diagram).

---

## 3. Changing Colors

Edit the `"colors"` object in `profile.json`. Both `"light"` (used on GitHub Light Mode) and `"dark"` (used on GitHub Dark Mode via `<picture>`) are supported:

```json
"colors": {
  "light": {
    "bg": "#FAF9F6",
    "surface": "#FFFFFF",
    "ink": "#14171A",
    "muted": "#5B6570",
    "border": "#DFE3E8",
    "accent": "#0D7A5F",
    "signal": "#D97706",
    "track": "#EAEEF2"
  },
  "dark": {
    "bg": "#0D1117",
    "surface": "#131920",
    "ink": "#E6EDF3",
    "muted": "#8B949E",
    "border": "#262E38",
    "accent": "#2EA07A",
    "signal": "#E08B3C",
    "track": "#1C232C"
  }
}
```

- `"accent"`: Primary teal/green route & active node color.
- `"signal"`: Subtle secondary signal pulse & destination indicator.
- `"bg"` / `"ink"` / `"muted"` / `"border"`: Canvas, typography, and hairline rule palette.

---

## 4. Changing the Trace Nodes (`ENGINEERING TRACE`)

Edit `"trace_nodes"` in `profile.json` (5 nodes):

```json
{
  "id": "01",
  "name": "SYSTEMS",
  "stack": "Python · C++ · DSA · Linux",
  "note": "Where everything starts.",
  "status": "active"
}
```

- Keep `"stack"` under ~34 characters and `"note"` concise so typography remains crisp on mobile viewports.
- Set `"status": "destination"` on the final node (`05`) to apply the subtle target pulse ring.

---

## 5. Editing Static Sections

Everything outside `<!-- TRACE_PROJECTS_START --> ... <!-- TRACE_PROJECTS_END -->` and `<!-- TRACE_DYNAMIC_START --> ... <!-- TRACE_DYNAMIC_END -->` in `README.md` (Identity, `CURRENT SIGNAL`, `NEXT HOPS`, and Footer) is never overwritten by `scripts/build.py`—edit those directly in `README.md`.
