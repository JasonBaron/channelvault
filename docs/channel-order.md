# Download order and subscription checks

Under **Downloads > Download order**, enable **Rotate channels** and choose a default publication order. Search for a channel to give it a different order or priority. Select **Save order**. The worker uses the changes the next time it picks a video. Existing downloads continue. No subscription scan is needed.

- High goes before Normal, then Low. A large High backlog can keep lower tiers waiting.
- Channels in a tier take turns. A channel that has never had a turn goes first, starting with the oldest queue entry. Redis remembers turns between runs. An attempted download uses a turn even if it fails.
- Newest and oldest use the original publication date. Undated items come last. The Downloads list is a browsing view and can differ from the order the worker uses.
- Individual **Download now** and **Retry** requests made while rotation is on go ahead of channel order. They still respect download windows. Automatic-only runs remain limited to auto-start items. Full scheduled runs rotate all eligible pending items, including older backlog. Ignored items and unresolved errors stay out.
- Turn rotation off to restore auto-start first and then queue arrival order. Saved channel preferences remain available.

Under **Schedule > Check subscriptions for new uploads**, choose a weekday and server time, twice weekly, daily, manual only, or a custom schedule. Save to change when subscriptions are checked. **Manual only** removes the automatic subscription check. You can still use **Rescan subscriptions** on Downloads. The existing queue, download window, and metadata refresh schedule are independent.

A less frequent scan still checks the configured number of recent videos, shorts and streams. A busy channel can publish more than that between checks. Increase the scan depth before a manual rescan to catch missed uploads.
