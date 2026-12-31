# Plex playlists and playback

This opt-in integration runs in the ChannelVault container. It uses one Plex TV library and one Plex account mapped to one ChannelVault account. The existing Plex scanner can continue matching episodes. No scanner update is required. Test with a small disposable playlist before using an existing collection.

## Test the connection on the Docker host

Run this in Bash from the Compose installation directory with Docker access. Replace `tubearchivist` with your application service name if different. Use a Plex token for the viewer you intend to import. [Plex’s token guide](https://support.plex.tv/articles/204059436-finding-an-authentication-token-x-plex-token/) describes testing with an account token. Keep it private. If Plex revokes the token, replace the mounted credential and recreate the app container.

This checks the installed command, lists TV sections and saves the credential only after the request succeeds. It refuses to overwrite an existing file. Use the server address reachable from the app container, preferably HTTPS. Leave the Plex Web path and token out of the URL.

```bash
(
  set -euo pipefail
  set +x
  umask 077
  docker compose images tubearchivist
  docker compose exec -T tubearchivist python manage.py plex_sync --help
  file=./secrets/plex_token
  if [[ -e "$file" || -L "$file" ]]; then
    echo "Token file already exists. Use the mounted checks below."
    exit 1
  fi
  read -rp 'Plex server URL including port: ' url
  read -rsp 'Plex token: ' token
  printf '\n'
  [[ -n "$url" && -n "$token" ]] || exit 1
  printf '%s\n' "$token" | docker compose exec -T -e "CV_PLEX_URL=$url" tubearchivist sh -ec '
    unset CV_PLEX_TOKEN_FILE
    IFS= read -r CV_PLEX_TOKEN
    export CV_PLEX_TOKEN
    exec python manage.py plex_sync --libraries
  '
  uid=$(docker compose exec -T tubearchivist id -u)
  gid=$(docker compose exec -T tubearchivist id -g)
  mkdir -p secrets
  set -C
  printf '%s\n' "$token" > "$file"
  chmod 0400 "$file"
  if [[ $(id -u) != "$uid" ]]; then sudo chown "$uid:$gid" "$file"; fi
)
```

Note the numeric key beside the TV library that contains the saved videos. If the list is empty, check the account’s library access and the Plex library type.

## Configure the app

Merge these keys into the existing application service and append the mount to its volumes. Preserve the current image, cache, media and other settings. Set the four variables below in your private `.env`. Start with pulls disabled. Run `docker compose config --quiet && docker compose up -d --no-deps tubearchivist`. In Portainer use the existing stack editor, its service name and an absolute host path to the protected token instead.

```yaml
services:
  tubearchivist:
    environment:
      CV_PLEX_URL: "${CV_PLEX_URL}"
      CV_PLEX_SECTION: "${CV_PLEX_SECTION}"
      CV_PLEX_USER: "${CV_PLEX_USER}"
      CV_PLEX_TOKEN_FILE: /run/secrets/plex_token
      CV_PLEX_PULL: "${CV_PLEX_PULL:-0}"
      CV_PLEX_PUSH: "${CV_PLEX_PUSH:-}"
    volumes:
      - type: bind
        source: "./secrets/plex_token"
        target: /run/secrets/plex_token
        read_only: true
        bind:
          create_host_path: false
```

| Variable | Value |
| --- | --- |
| `CV_PLEX_URL` | Plex server origin, including the port if needed |
| `CV_PLEX_SECTION` | Numeric TV library key. Use `--libraries` to look it up. |
| `CV_PLEX_USER` | Exact ChannelVault login for this Plex user |
| `CV_PLEX_PULL` | `0` for manual use, `1` to import playback once per enabled processing window |
| `CV_PLEX_PUSH` | Leave blank to disable. List only [managed playlist pairs](#scheduled-playlist-push), for example `PLabc:123,PLxyz:456`. |

## Preview with the mounted token

Run these in the same Bash session. Use just the ID after `/playlist/`. Check that you selected the intended viewer and TV section before applying either change.

```bash
docker compose exec -T tubearchivist python manage.py plex_sync --libraries
read -rp 'ChannelVault playlist ID: ' playlist
docker compose exec -T tubearchivist python manage.py plex_sync --playlist "$playlist"
docker compose exec -T tubearchivist python manage.py plex_sync --playback
```

## Playlist export

After configuring the stack, run the commands separately. Review the preview before applying. Use the ID from the local playlist page. Both custom and imported playlists are supported.

```bash
docker compose exec -T tubearchivist python manage.py plex_sync --playlist "$playlist" --apply
docker compose exec -T tubearchivist python manage.py plex_sync --playlist "$playlist"
```

The first apply creates a regular video playlist ending in `[CV:PLAYLIST_ID]`. For later changes, confirm the numeric Plex key from the preview. Keep the suffix intact. Use a dedicated playlist because manual additions to that playlist will be removed on the next apply.

```bash
read -rp 'Managed Plex playlist key from preview: ' key
docker compose exec -T tubearchivist python manage.py plex_sync --playlist "$playlist" --target "$key" --apply
```

- Matching uses the final `channel_id/video_id.mp4` pair under the selected Plex library. Missing or ambiguous Plex matches stop the run. Rescan the library and preview again.
- Order follows the stored playlist, including an intentional reversal or repeated video. Missing, queued, ignored and deletion-excluded entries are omitted. Offline indexed files, partial reads and unexpected results stop sync. An empty result requires `--allow-empty` as well as the target and apply flags to clear existing membership.
- The tool adds entries before pruning and verifies the final order. Plex edits are separate requests. If a server refuses a duplicate or the connection drops, some edits may already have succeeded. Preview again before retrying. No media is deleted.
- Hiding a playlist or owner stops export for that user. Hiding or deleting a source playlist does not remove the existing Plex copy. Scheduled writes require explicit pairing and an enabled planner.

Other clients can request the authenticated, read-only `GET /api/playlist/{playlist_id}/sync/` snapshot. Each entry has the original one-based position, YouTube ID and relative media path. Omission counts are by reason. A hidden or absent playlist returns 404. An incomplete check returns 503. Preserve the last good copy on failure.

## Scheduled playlist push

ChannelVault manages membership and order. The Plex scanner continues matching library files. Turn this on only for dedicated Plex playlists that ChannelVault can update. Playback import has its own switch.

1. Use the manual export above to create or verify a dedicated playlist. Run its preview again. Confirm **Already in order**, the numeric Plex playlist key and the `[CV:PLAYLIST_ID]` suffix. The playlist key differs from the TV library section.
2. Test the pair with a one-time environment override. Substitute your local playlist ID and its matching Plex key. The first command reads only. The second saves the verified starting order for a matching pair. Later applications can change Plex membership.

```bash
pair='PLabc:123'
docker compose exec -T -e "CV_PLEX_PUSH=$pair" tubearchivist python manage.py plex_sync --push
docker compose exec -T -e "CV_PLEX_PUSH=$pair" tubearchivist python manage.py plex_sync --push --apply
```

3. Add the same value to `CV_PLEX_PUSH` in your stack, redeploy and enable **Media processing → Overnight Planner**. Separate pairs with commas. Each source and target must be unique. The worker checks once per open window and after successful downloads. It groups downloads for up to the next eligible check, at least five minutes between successful runs. Work outside the window waits until the next one. Pausing the planner stops new automatic runs. Manual commands ignore the schedule.
4. After a change, check the next preview and the actual order in Plex. Clear the variable and redeploy to stop future pushes. This leaves existing playlists intact.

The worker waits for every eligible file to have a unique Plex match. If Plex is still indexing, it retries in 15 minutes while the window is open. It never creates a scheduled target, clears an empty source, deletes media or changes an unrelated playlist. Matching membership and order require no Plex writes.

If an edit in Plex changes the last verified order, a read fails, or a playlist becomes hidden, that pair is held. Other pairs may still finish. Run `plex_sync --push` for the affected keys and use the individual preview above. Inspect both lists before approving a manual export. To keep Plex edits, remove the pair from the configuration before resuming. To restore ChannelVault order, use the manual export with the confirmed target and run the paired check again. A lost checkpoint also requires matching lists. A Plex update spans multiple requests, so avoid editing the playlist during a push.

## Playback import

```bash
docker compose exec -T tubearchivist python manage.py plex_sync --playback
docker compose exec -T tubearchivist python manage.py plex_sync --playback --apply
docker compose exec -T tubearchivist python manage.py plex_sync --playback
```

With no new playback or ratings, the last preview should report `0 changes`.

The import updates personal records for matched videos. It stores Plex's reported play count, last played timestamp, offset and personal vote. Repeating the same pull adds no plays. Unknown and ambiguous files are skipped. Existing observations remain when an item disappears. Only current library items contribute to watched runtime.

**Overview → Watch progress** combines local watched flags and the mapped viewer's Plex plays. A positive play count contributes one watched video even if it was watched locally as well. Imported Plex plays are displayed separately and include repeats. A partial offset alone never marks a video watched. The offset is recorded for reconciliation and leaves the local resume point untouched. Shared watched icons and automatic cleanup still use local flags.

| Personal Plex rating | ChannelVault |
| --- | --- |
| 3 through 5 stars | Thumbs up |
| Above 0 and below 3 stars | Thumbs down |
| Unrated or zero | No imported vote |

Only the personal [Plex userRating](https://python-plexapi.readthedocs.io/_/downloads/en/stable/pdf/#page=191) is used. Its ten-point scale makes 6 the threshold for three stars. Clearing a Plex vote clears the imported vote on the next observation. A local vote wins, and clearing a vote in ChannelVault suppresses future imported votes for that video. Nothing submits a vote or view to YouTube.

To automate playback import, set `CV_PLEX_PULL=1`, redeploy and enable **Media processing → Overnight Planner**. The worker checks the processing window and pause state, records a successful session by its starting date and retries failures after 30 minutes while the window is open. A window crossing midnight counts once. Review other queued processing work before enabling a window. Set the variable back to `0` and redeploy to stop future pulls.

## Check the overnight run

In **Overnight Planner**, turn on **Schedule processing**, choose the start days and hours in the displayed time zone, select a device and click **Save plan**. Resume the queue if paused. No encoding job is needed. The Downloads window is separate. The planner can also start other work you already queued.

After the window opens, check the scheduler and the last successful window. This reads only the planner settings and Plex status.

```bash
docker compose exec -T tubearchivist python manage.py shell -c '
import os
from stats.src.processing import state, PeriodicTask, TASK
print("Pull enabled", os.getenv("CV_PLEX_PULL") == "1")
print("Scheduler enabled", PeriodicTask.objects.filter(name=TASK, enabled=True).exists())
with state(False) as d:
    print({k: d["plan"][k] for k in ("enabled", "days", "start", "end")})
    print({k: d.get(k) for k in ("paused", "plex_day", "plex_retry")})
'
docker compose logs --since 24h tubearchivist 2>&1 | grep -E 'Plex playback:|Plex pull failed|Plex push'
```

Days run from Monday (0) through Sunday (6). `plex_day` is the starting date of the last successful automatic run. A manual import leaves it unchanged. `plex_retry` is the earliest retry time in Unix seconds after a failure. Check the matched count and **Overview → Watch progress** for the mapped viewer. A successful empty import can mean the library or user is wrong.

## Trial checks

Use a playlist with a missing middle video, an ignored video, an exclusion and a video shared with another playlist. Compare the preview with the saved order, apply to a test playlist, reverse it, apply again and run a third preview. Expect no pending edits. Verify the shared file and unrelated playlist are unchanged.

Watch one episode twice, leave another partially played and compare an unrated video, a two-star vote and a three-star vote. Import twice and compare both accounts. Check a subsequent overnight run, the next morning's restart and a local vote override.
