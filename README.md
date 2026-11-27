# Rohan's GitHub workbench

A public project directory and daily GitHub work log. Built with Zola and the
[Doordarshan](https://github.com/oddship/doordarshan-zola) theme, pinned as a submodule.
Writing and personal pages live at https://rohanverma.net.

## Develop

```sh
git submodule update --init --recursive
python3 scripts/collect.py --offline
zola serve
```

Use Zola 0.21.0 and Python 3.12+. No pip or Node dependencies are required.
To refresh public GitHub data, run `GITHUB_TOKEN=… python3 scripts/collect.py`
with the token supplied through your environment, never committed.

## Data and daily updates

`data/settings.json` controls owners, excluded repositories, and selected projects.
The collector includes public original repositories from `rhnvrm` and `oddship`,
including archived ones. Repository push times are labeled as such; the homepage's
"Working on" section comes from Rohan's own recorded contributions.

The 06:47 IST refresh job collects public events and authored commits. Commit
collection covers at least 14 days, extending back to one day before the last
successful snapshot after an outage. IDs deduplicate overlapping records. Push
events discover contribution repositories beyond the configured owners; historical
contribution repositories are checked even after their events expire. Archived
repositories are included when pushed within the recovery window.
Events include PR actions, reviews,
issues, and published releases; stars and private activity are excluded. This is
an observed public work log, not an exhaustive account of all GitHub work. GitHub
limits the public event feed to 300 records. Events that have expired cannot be
recovered through this feed. When retained events no longer overlap the previous
snapshot, `event_gaps` records the uncovered interval and the work log displays a
notice. Commit backfills run independently of event retention. New external
repositories whose events have already expired may still be missed.
Collected records
are deduplicated and retained in Git, with days grouped in Asia/Kolkata.

API failures stop the refresh before writes and leave that job visibly failed.
The separate build job still renders the saved snapshot and can deploy it, keeping
its original update timestamp. Pushes and pull requests only build saved data and
do not call the collection API. Scheduled and manual runs refresh data first; a
successful refresh passes its committed revision to the build. The first snapshot
was seeded from public repo metadata and authored commits.

`data/profile-activity.md` is generated from this same snapshot. The profile repo
reads this public file with its own workflow and own `GITHUB_TOKEN`, so no token
with cross-repository write permissions is needed. Merge the workbench PR before
running the profile updater. Activity history is also published at `/github.json`.

## Publish

Use **Settings → Pages → Build and deployment → Source → GitHub Actions**.
The legacy branch source runs Jekyll against the repository and serves the README
instead of the Zola site. Only the Actions publisher should deploy this site.
Run **Refresh and publish GitHub workbench** to refresh and publish manually.
Pushes to `master` publish the saved snapshot; the daily schedule refreshes it and
publishes the result. Pull requests and other branches build from the
saved snapshot and upload a downloadable `site-preview` artifact without deploying.
No additional secrets are needed. GitHub schedules can be delayed and may be
disabled after 60 days of repository inactivity; check the displayed update date
and re-enable the workflow if needed. Keep branch rules compatible with the bot's
history commit, or explicitly allow the updater.

The profile repository updates at 08:17 IST. Its manually written introduction and
selected-project list remain outside the generated markers.

## Legacy links

`data/redirects.json` maps all original Jekyll post paths to verified corresponding
paths in rohanverma.net's source. Static redirect pages retain a clickable fallback
and canonical link. Legacy post sources remain under `legacy/` for reference.
