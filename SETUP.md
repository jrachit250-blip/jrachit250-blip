# TRACE GitHub Profile Setup

## 1. Target Repository

This project is deployed to:

`jrachit250-blip/jrachit250-blip` (and is portable to `Aagam124/Aagam124`).

## 2. Install

1. Clone or initialize your profile repository (`jrachit250-blip/jrachit250-blip` or `Aagam124/Aagam124`).
2. Push all files from this directory to `main`:
   ```bash
   git init -b main
   git add .
   git commit -m "feat: initialize TRACE profile"
   git remote add origin https://github.com/jrachit250-blip/jrachit250-blip.git
   git push -u origin main
   ```

## 3. Enable GitHub Actions

1. Open **Settings → Actions → General** on `Aagam124/Aagam124`.
2. Under **Workflow permissions**, select **Read and write permissions** and click **Save**.
3. The workflow uses the built-in `GITHUB_TOKEN`; no personal access token or external secrets are required.

## 4. Run Manually & Schedule

- Open **Actions → TRACE Telemetry → Run workflow** to trigger an immediate sync.
- The workflow also runs automatically every **6 hours** (`17 */6 * * *`) and on pushes to `scripts/config.json` or `scripts/update_telemetry.py`.
- It only creates a commit (`chore: update GitHub telemetry`) when `README.md`, `assets/`, or `data/` actually changes.

## 5. Protected README Markers

The updater modifies **only** the block between:

```markdown
<!-- TRACE_DYNAMIC_START -->
...
<!-- TRACE_DYNAMIC_END -->
```

Everything else in `README.md` (`<!-- HERO -->`, `<!-- ENGINEERING TRACE -->`, `<!-- DESTINATIONS -->`, `<!-- CURRENT SIGNAL -->`, `<!-- NEXT HOPS -->`, `<!-- FOOTER -->`) is static and never overwritten.

## 6. Configuration (`scripts/config.json`)

- `username`: GitHub account to query (`"Aagam124"`).
- `excluded_repositories`: Repo names to exclude from counts/languages (defaults to `["Aagam124"]`).
- `commits_days`: Trailing window for commit counting (`365`).
- `themes.light` / `themes.dark`: Color palette tokens for `trace*.svg` and `telemetry*.svg`.
- `trace_nodes`: The 5 Engineering Trace hops shown in `assets/trace.svg` and `assets/trace-dark.svg`.
- `destinations`: Short destination labels branching out from Node 05 (`IMPACT`).
