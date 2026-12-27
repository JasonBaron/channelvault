# Plex playlists and playback

This opt-in integration runs in the ChannelVault container. It uses one Plex TV library and one Plex account mapped to one ChannelVault account. The existing Plex scanner can continue matching episodes. No scanner update is required. Test with a small disposable playlist before using an existing collection.

## Configure the app

Start with scheduled pulls off. Use the token of the person whose playback and personal ratings you want to read. A server owner's token reads that owner's activity. Verify the mapping with a known rating before enabling the planner.

In Portainer, merge these entries into the **application service** in the Stack editor. Keep its image, existing environment and mounts. Add the variables to the stack's environment section as well. Use a server URL reachable from the container, preferably HTTPS. Leave credentials out of the URL.

```yaml
environment:
  CV_PLEX_URL: ${CV_PLEX_URL}
  CV_PLEX_SECTION: ${CV_PLEX_SECTION}
  CV_PLEX_USER: ${CV_PLEX_USER}
  CV_PLEX_TOKEN_FILE: /run/secrets/plex_token
  CV_PLEX_PULL: ${CV_PLEX_PULL:-0}
volumes:
  - /opt/channelvault/secrets/plex_token:/run/secrets/plex_token:ro
```

| Variable | Value |
| --- | --- |
| `CV_PLEX_URL` | Plex server origin, including the port if needed |
| `CV_PLEX_SECTION` | Numeric TV library key. Use `--libraries` to look it up. |
| `CV_PLEX_USER` | Exact ChannelVault login for this Plex user |
| `CV_PLEX_PULL` | `0` for manual use, `1` to import playback once per enabled processing window |

Create the token file on the Docker host before adding the mount. Keep it outside the repository and media folders, readable only by the service and administrator. The file contains the token alone. For a session without a file mount the command also accepts `CV_PLEX_TOKEN` through its environment. Never paste a token into a command line, screenshot or issue.

## Preview without changing the stack

With the new image running, use Bash on the Docker host. This example assumes the app container is named `channelvault`. The first command lists the libraries available to that token. The remaining commands only preview changes.

```bash
(
  set -e
  read -rp 'Plex server URL: ' CV_PLEX_URL
  read -rsp 'Plex token: ' CV_PLEX_TOKEN
  printf '\n'
  export CV_PLEX_URL CV_PLEX_TOKEN
  docker exec -e CV_PLEX_URL -e CV_PLEX_TOKEN channelvault python manage.py plex_sync --libraries
  read -rp 'TV section number: ' CV_PLEX_SECTION
  read -rp 'ChannelVault username: ' CV_PLEX_USER
  read -rp 'Playlist ID from the ChannelVault URL: ' playlist
  export CV_PLEX_SECTION CV_PLEX_USER
  preview_plex_sync() {
    docker exec -e CV_PLEX_URL -e CV_PLEX_TOKEN -e CV_PLEX_SECTION -e CV_PLEX_USER \
      channelvault python manage.py plex_sync "$@"
  }
  preview_plex_sync --playlist "$playlist"
  preview_plex_sync --playback
)
```

## Playlist export

After configuring the stack, run the commands separately. Review the preview before applying. Use the ID from the local playlist page. Both custom and imported playlists are supported.

```bash
docker exec channelvault python manage.py plex_sync --playlist PLAYLIST_ID
docker exec channelvault python manage.py plex_sync --playlist PLAYLIST_ID --apply
```

The first apply creates a regular video playlist ending in `[CV:PLAYLIST_ID]`. For later changes, confirm the numeric Plex key from the preview. Keep the suffix intact. Use a dedicated playlist because manual additions to that playlist will be removed on the next apply.

```bash
docker exec channelvault python manage.py plex_sync --playlist PLAYLIST_ID --target PLEX_KEY --apply
```

- Matching uses the final `channel_id/video_id.mp4` pair under the selected Plex library. Missing or ambiguous Plex matches stop the run. Rescan the library and preview again.
- Order follows the stored playlist, including an intentional reversal or repeated video. Missing, queued, ignored and deletion-excluded entries are omitted. Offline indexed files, partial reads and unexpected results stop sync. An empty result requires `--allow-empty` as well as the target and apply flags to clear existing membership.
- The tool adds entries before pruning and verifies the final order. Plex edits are separate requests. If a server refuses a duplicate or the connection drops, some edits may already have succeeded. Preview again before retrying. No media is deleted.
- Hiding a playlist or owner stops export for that user. Hiding or deleting a source playlist does not remove the existing Plex copy. No scheduled task writes to Plex.

Other clients can request the authenticated, read-only `GET /api/playlist/{playlist_id}/sync/` snapshot. Each entry has the original one-based position, YouTube ID and relative media path. Omission counts are by reason. A hidden or absent playlist returns 404. An incomplete check returns 503. Preserve the last good copy on failure.

## Playback import

```bash
docker exec channelvault python manage.py plex_sync --playback
docker exec channelvault python manage.py plex_sync --playback --apply
```

The import updates personal records for matched videos. It stores Plex's reported play count, last played timestamp, offset and personal vote. Repeating the same pull adds no plays. Unknown and ambiguous files are skipped. Existing observations remain when an item disappears. Only current library items contribute to watched runtime.

**Overview → Watch progress** combines local watched flags and the mapped viewer's Plex plays. A positive play count contributes one watched video even if it was watched locally as well. Imported Plex plays are displayed separately and include repeats. A partial offset alone never marks a video watched. The offset is recorded for reconciliation and leaves the local resume point untouched. Shared watched icons and automatic cleanup still use local flags.

| Personal Plex rating | ChannelVault |
| --- | --- |
| 3 through 5 stars | Thumbs up |
| Above 0 and below 3 stars | Thumbs down |
| Unrated or zero | No imported vote |

Only the personal [Plex userRating](https://python-plexapi.readthedocs.io/_/downloads/en/stable/pdf/#page=191) is used. Its ten-point scale makes 6 the threshold for three stars. Clearing a Plex vote clears the imported vote on the next observation. A local vote wins, and clearing a vote in ChannelVault suppresses future imported votes for that video. Nothing submits a vote or view to YouTube.

To automate playback import, set `CV_PLEX_PULL=1`, redeploy and enable **Media processing → Overnight Planner**. The worker checks the processing window and pause state, records a successful session by its starting date and retries failures after 30 minutes while the window is open. A window crossing midnight counts once. Review other queued processing work before enabling a window. Set the variable back to `0` and redeploy to stop future pulls.

## Trial checks

Use a playlist with a missing middle video, an ignored video, an exclusion and a video shared with another playlist. Compare the preview with the saved order, apply to a test playlist, reverse it, apply again and run a third preview. Expect no pending edits. Verify the shared file and unrelated playlist are unchanged.

Watch one episode twice, leave another partially played and compare an unrated video, a two-star vote and a three-star vote. Import twice and compare both accounts. Check a subsequent overnight run, the next morning's restart and a local vote override.
