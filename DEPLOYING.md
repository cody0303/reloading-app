# Deploying

How this repository's releases reach its own server. If you run your own copy, the Docker section of the
[README](README.md) is all you need; this file is for the maintainer, or for anyone adapting the pipeline.

## Release by version tag

Releases are driven by version tags (`v57`, `v58`, …); there is no tarball to upload by hand.

1. Commit and push to `main`; CI runs the tests.
2. Push a tag `vNN`. `release.yml` then:
   - runs the tests (a failure publishes nothing),
   - attaches `reloading-app_NN.tar` and its SHA-256 to a GitHub release,
   - builds the image and pushes `ghcr.io/cody0303/reloading-app:vNN` (and `:latest`) with the version baked in (shown in Settings),
   - commits the new image pin to the `deploy` branch, which holds only `docker-compose.portainer.yml`.
3. Portainer (Git stack on the `deploy` branch, polling) sees the new commit and redeploys the pinned image within a couple of minutes.

Notes:
- Images are always pinned to a version, never `:latest`; Portainer CE cannot force a re-pull.
- The image has a health check (it asks `/api/stats` every 30 seconds), so Portainer shows the container as healthy or unhealthy. Unhealthy is a warning only: Docker doesn't restart a container for it.
- The repository is public, so Portainer can clone the `deploy` branch without a token. If the GHCR package is private, Portainer needs a `ghcr.io` registry login (a token with `read:packages`).
- `docker-compose.portainer.yml` maps the app to port 5002 on the host and keeps the database in the external volume `reloading-app-data`. Redeploying keeps it. **Never run `docker compose down -v`**.

## Image cleanup

`prune-images.yml` runs on the 1st of each month and deletes all but the newest 10 versions of the image in GHCR. It never deletes the version pinned on the `deploy` branch or the one tagged `latest`, and stops without deleting anything if it can't read the pin. Run it by hand from the Actions tab for a dry run (the checkbox is ticked by default) to see what it would remove. Versions older than the newest 10 can't be rolled back to without a rebuild.

## If Portainer stops updating

Portainer's polling job can stall without logging an error. Check the `deploy` branch's `docker-compose.portainer.yml` on GitHub: if it names the newest version, the pipeline did its part, and `docker restart portainer` (this restarts only Portainer, not your containers) gets it polling again. If the file is behind, look at the release run for the newest tag in the Actions tab.

## Backups on this server

`/api/backup` is pulled nightly from the LAN (`http://<docker-host>:5002/api/backup`) by Home Assistant, whose Google Drive backup add-on carries it off-site. To restore into this server's volume:

```bash
docker run --rm -v reloading-app-data:/data -v "$(pwd)":/backup alpine cp /backup/reloading_backup.db /data/reloading.db
```
