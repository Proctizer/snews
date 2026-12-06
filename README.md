# SNEWS

**Simple news.** A phone-friendly page that lists the day's headlines and nothing else. No fluff. Vibe-coded with love

Live site: https://proctizer.github.io/snews/

## How it works

1. A script reads news feeds from several outlets for each topic.
2. It uses Claude to group articles about the same story and write one plain headline for each: short, neutral, no clickbait.
3. Stories are ranked by how many outlets covered them, so the biggest news comes first. Quiet topics show fewer stories, or none.
4. A story already shown on an earlier day is skipped unless there's a significant development, which is marked "Update".
5. The results are saved, along with the last 7 days of history.
6. The page then shows them, with a day divider for each day.

A scheduled GitHub Actions job runs the script three times a day and saves the new `headlines.json` to this repo, and GitHub Pages serves the site.

## Files

| File | What it does |
| --- | --- |
| `index.html` | The app. Everything (layout, styles, code) is in this one file. |
| `snews_fetch.py` | Fetches the feeds and writes the headlines. |
| `headlines.json` | The headlines and a week of history. Updated automatically. |
| `.github/workflows/update.yml` | The schedule that runs the script. |



## Notes

Headlines are machine-written summaries of other outlets' reporting. Tapping one opens the original article. Check the source before relying on anything important.
