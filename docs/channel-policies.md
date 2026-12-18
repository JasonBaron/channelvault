# Channel profiles and archive protection

Start with one subscribed channel. You need an administrator account to make these changes. Existing channels keep their current settings until you assign a profile or save overrides.

## Try a profile

1. In **Settings → Application → Channel profiles**, choose a reusable profile. Edit it, duplicate it or create your own. Reset restores a built-in to its factory rules and a custom profile to the version you first saved. Remove a custom profile only after detaching it from every channel.
2. Open **Channels → select a channel → About**. Choose **Gaming** for the last 30 days of uploads, up to 1080p and a retention review after 90 days from download. Change just the fields that should differ for that channel.
3. Use **Preview uploads** to check the draft against YouTube without adding anything to the queue. **Review saved videos** uses your local index. Neither action changes existing files.
4. Choose **Save channel policy**. Verify it after reloading. The next subscription scan uses the new rules. Changing a policy does not remove pending items or start a backfill.
5. For channels you want to keep, open **Library → Channel archive protection**, select the channel and turn on **Always archive this channel**. This switch saves immediately, independently of the selected profile. You can also change it on the channel's About page.

## Which settings win?

A channel's explicit policy changes take precedence over the linked profile. A blank format falls back to your existing channel and application settings. A profile with an explicit format takes precedence while active. Global format sorting still applies. Detach the profile, clear its overrides and save to return to the original settings.

Editing or resetting a profile updates all linked channels except their explicit overrides. Switching profiles in the individual editor resets the draft overrides. Applying one saved profile to several channels in Settings preserves their individual overrides and archive protection. Start with a few channels. Each batch can contain up to 100.

## What gets downloaded?

- These discovery rules apply to channel subscription scans. Direct imports and separate playlist subscriptions have their own paths. An assigned format and active window can still affect downloads for that channel.
- Your existing scan depth controls how far ChannelVault looks on each available tab. Zero disables that tab. Increasing the age range does not increase the scan depth. YouTube can return approximate dates. Items without a usable date are skipped when an age limit is active.
- Filters narrow the list before the newest limit is applied. Eligible saved, queued and ignored items within the scanned results count toward that limit. Use comma-separated title phrases or exact indexed playlist names or IDs. A playlist filter requires the playlist to be indexed first.
- Live and upcoming items wait. Members-only items identified by the source require opt-in and an account with access. The source may only report restrictions when a download starts.
- Manual imports only skips automatic channel discovery. It leaves existing queue entries alone. With a custom daily window, both the global and channel windows must permit a new transfer. Times use the server timezone. Check for overlap again after changing the global window. A transfer in progress can finish.

## Retention and deletion

The general retention default starts at **Keep everything**. Choose inheritance to follow it. An explicit profile or channel rule can instead flag videos by days since download, days since watching, newest count or decimal GB. Protected videos still consume space.

**New retention rules are review only.** Existing automatic watched-video deletion stays active wherever you already enabled it. Turning on **Always archive this channel** protects the channel from that automatic cleanup and retention review. The Archive profile alone does not disable existing watched cleanup. Manual deletion is still possible. Removing protection can make files eligible at the next cleanup.

## Deployment notes

Back up SQLite and the Elasticsearch index before deployment. Start all app and worker processes from the same build. The Django migration adds a separate channel policy table. Existing Elasticsearch channel settings are left in place. Verify the migration with `python manage.py showmigrations channel` in the app container. Check for a marked 0001_initial entry.

Before rolling back, remove custom channel windows while running the new build so their scheduled tasks are removed. Check existing automatic deletion settings first. Older builds do not enforce the new protection switch.
