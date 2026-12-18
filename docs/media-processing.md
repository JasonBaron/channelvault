# Media processing

Administrators can open **Processing** in the sidebar. Start with a short library video and one CPU trial. The dashboard never replaces a library file or starts a library-wide conversion.

## Live Queue

1. Pick a target under Recommendations. The reference table uses the [NVENC trials](media-optimization.md). It stays separate from your local results. The initial 25% is a test target, with no automatic conversions.
2. Open **Choose a video for a trial**. Search by title, channel, tag or video ID, or show the latest 20 downloads. Select an encoder and queue a trial. Look under Recent results for actual savings and VMAF. Pause stops new batches. Hold or remove individual waiting jobs.
3. Try the same video with another device by selecting its name explicitly. A matching retained trial with the same source fingerprint, target and device choice is skipped unless it failed or was interrupted. The fingerprint uses channel, file size and modification time. It is not a content hash.

Each trial reads an SDR H.264 MP4 up to 1080p with a single AAC track and at least a minute of material. It samples three keyframe-aligned clips around 20%, 50% and 80%, targeting ten seconds each. FFmpeg copies audio and re-encodes video to HEVC. Sampling VMAF every fifth frame gives a quick screen. Passing all three cuts warrants further review. Sample savings cannot predict a whole library's savings.

## Overnight Planner

Scheduling starts off. Select start days in the server timezone. For a Monday 23:00 to 07:00 window, Tuesday 06:59 is inside the window. Leaving it open allows the batch to finish. The separate download schedule stays intact. Turning off scheduling releases queued trials. Pause first to keep them waiting.

Select up to three parallel trials, one per device. The planner shows the proposed batches of waiting jobs. The next batch starts after all jobs in the previous one finish. Estimates are omitted until comparable local timings exist. The CPU uses x265. NVIDIA selection requires nvidia-smi and NVENC access in the worker container. The driver must support the image's FFmpeg build. Successful host tests alone cannot establish that. Assignments to a missing GPU wait. Remove and requeue on another device if needed.

Choose default profile suggestions under **Show types and default profiles**. A matched video tag takes priority over a category, followed by the [historical YouNiverse lookup](../backend/stats/catalog/README.md). Mixed matches within one tier go to Other. Selecting a profile and saving the plan only changes suggestions. Applying a suggestion to an unassigned channel requires explicit confirmation and can change future downloads and retention. Review its settings first. Archive-protected channels and the Archive profile are excluded from trials.

## Operations

The API and Celery workers must share the same local cache and media mounts. The first queued trial registers a one-minute Celery Beat check in the existing scheduler. Manual actions also request immediate dispatch. Jobs use a single-host file lock. Interrupted work is marked for review on the next check. Preserve /cache/processing-v1.json alongside the database when backing up. The queue retains up to 150 entries and evicts finished entries first.

Keep at least 2 GiB of cache space free. Temporary files are removed at the end of each cut. A hard stop may leave cv-cut- directories in the cache. Verify no worker is using them before cleanup. For failed trials check the worker log with the job ID. No caption generation, whole-file replacement or remote statistics are enabled by this feature.
