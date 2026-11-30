# Setup (5 minutes)

1. Copy EVERYTHING in this folder into your profile repo (the repo named `jrachit250-blip`),
   keeping the folder structure (`.github/`, `scripts/`, `assets/`, `data/`, `profile.json`, `README.md`).
   Delete the old `.svg` files from the repo root.
2. Repo -> Settings -> Actions -> General -> Workflow permissions -> select "Read and write permissions" -> Save.
3. Repo -> Actions tab -> "Update profile" -> "Run workflow". Wait ~30 seconds.
4. Open your profile page and refresh. From now on it refreshes itself every 6 hours.

## What updates by itself
Repos count, stars, followers, language percentages (real bytes of code), each project's language / stars / forks / "pushed X ago",
the recent-commits log, and the "auto-updated" time in the footer.

## What you edit (profile.json)
Bio, focus, studying, roadmap steps (status: done / active / next), and the `projects` list.
To feature a new project, add `{ "repo": "RepoName", "title": "...", "stack": "...", "tagline": "..." }`.
