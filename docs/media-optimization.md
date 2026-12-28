# Media optimization rules and evidence

This is a working record of trials and proposed behavior. ChannelVault does not yet re-encode downloads automatically, send community statistics or submit media to Scriberr.

## Optional video trials

Under **Settings > Application > Experimental features**, an administrator can enable **Video compression trials** for all admins. This is off by default. The **Processing** page then offers temporary HEVC samples. These are lossy tests. They never replace library files. Reference results do not measure savings in your library.

Disabling trials hides the controls and stops new batches. An active batch can finish. Waiting jobs and results are kept. Enabling trials again lets queued jobs run under the saved schedule. Timeline previews have a separate switch. Both experimental settings persist in the mounted cache under `/cache/features`.

## Run a local comparison

Use [the comparison script](../tools/compare_hevc.py) on a local Docker host with Python 3.10 or newer and a trusted ChannelVault Linux image already installed. It uses the image of the running `tubearchivist` container. Set `--app NAME` or `--image LOCAL_IMAGE` to change that. No changes to the running service or its GPU allocation are needed. Use a host path on the same machine as the Docker daemon. Windows users need a Linux environment.

Start with a local 8-bit SDR H.264 MP4 at least one minute long. Choose one command. Without a device flag the script runs CPU only.

```bash
python3 tools/compare_hevc.py /path/to/sample.mp4
python3 tools/compare_hevc.py /path/to/sample.mp4 --gpu 0
python3 tools/compare_hevc.py /path/to/sample.mp4 --gpu 0 1
python3 tools/compare_hevc.py /path/to/sample.mp4 --host-encoder --gpu 0 1
python3 tools/compare_hevc.py /path/to/sample.mp4 --vaapi /dev/dri/renderD128
```

- The tool copies short cuts near 20%, 50% and 80% into a private cache. It can also read a folder containing `1-original.mp4`, `2-original.mp4` and `3-original.mp4`. A prior `/tmp/cv-trial-*` folder inside the app can be copied with `--save-only` before replacing the container. This path pattern always selects the container, even if the host has a matching folder. For local clips, use a different directory or a relative path. The app user must own the trial folder and its three regular files. Group or world writes and linked clips are rejected. Use the printed host clip path on later runs.
- Containers run offline, one at a time, with a two CPU and 2 GiB limit. Only extraction sees the selected read-only source file. Encoding reads the short cuts and writes to a dedicated results directory. Leave room for all outputs in the cache. No samples or results are uploaded.
- The default NVIDIA path requires a working host driver, Docker GPU runtime and an NVENC device. List indices with `nvidia-smi -L`. Linux VAAPI requires a working render node and user-space drivers in the image. Each requested GPU must pass a generated HEVC encode. Device flags grant the disposable test containers hardware access. Only run trusted images. CPU capability and device support vary by architecture and driver.
- The baseline uses x265 fast CRF 24. NVENC uses preset p5 with VBR target quality 21, 24 and 27. VAAPI tries constant quantizers 21, 24 and 27. Encoding runs one clip at a time, using software decode and copied audio. Larger size changes are positive in the summary. The fifth percentile quality score (p05) helps spot weak frames. Inspect the actual video too.
- CPU and repeat-run checks passed with synthetic clips on a Docker Desktop host using a Linux AMD64 image. Host NVENC ran on two real devices. Container NVENC depends on driver compatibility. VAAPI remains untested. Native VideoToolbox and dedicated Quick Sync presets are future options.

### If NVIDIA encoding works on the host only

Choose `--host-encoder` if the image requires a newer NVENC API than the host driver supports. This switch applies only to the comparison tool. It leaves the service, driver and media library alone. Use a trusted local file and run as a regular user with Docker access. Both FFmpeg and FFprobe must be on your host PATH.

- CPU and NVIDIA encoding run under your account on the host, outside the container's CPU and RAM limits. The encoder uses the same x265 thread settings. Only the selected NVIDIA device is exposed to the FFmpeg process. VAAPI still uses the container path.
- ChannelVault's image performs source cutting and VMAF scoring in offline containers. The score pass needs no GPU access. Hardware checks use five generated frames. Seeing an encoder in the FFmpeg list alone does not establish driver compatibility.
- Prefer the original host MP4 or the printed reusable clips folder. Replacing the application container discards its temporary trial files. A missing clip error occurs before any GPU check.
- Keep the same user account when rerunning. Host and container runs use separate caches, including the host binary digests and version information in host mode. Do not compare timings across different FFmpeg builds as though only the hardware changed.
- If a gate or inference service reports an NVML initialization error, check it separately. A process can lose device access even when the underlying host and new containers can see the GPU. See [NVIDIA's container troubleshooting guide](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/troubleshooting.html).

## Idempotency

**Benchmark behavior today.** The default cache is `~/.cache/channelvault-compare`. It is local and private. A lock prevents concurrent writers to the same cache. Cache identity includes the ordered input clip hashes, image ID, script digest, host details and selected device information. Use distinct caches on separate machines. Device details help invalidate results when drivers change but cannot detect every firmware or environment change.

Reruns still acquire the inputs and check device availability. Each verified output and its saved timings are reused when hashes and sizes match. Missing or damaged output is rebuilt individually. Use a new `--cache` directory for independent timings. The cache contains playable clips, hashes and measurements. Keep it out of Git.

**Acceptance check.** Run the same input twice. The second pass should print three reuse messages for CPU and nine per working GPU. In a disposable copy of the cache, change one encoded clip. Verify only that clip is rebuilt. The CPU test passed both checks.

**Design for future application jobs.** Keep these guarantees separate from the standalone benchmark.

1. Identify media by provider and stable source ID. Record the original fingerprint, derived fingerprints and processing history. Never treat the previous output as the next original. Preserve history when an original is downloaded again.
2. Give each operation a unique key based on its source fingerprint, operation, normalized effective settings and encoder or model revision. Use audio fingerprints for transcription so video-only changes can reuse existing transcripts. A renamed profile should have no effect.
3. Claim work atomically. Persist the job state, input, expected output and validation evidence. Stage to a private temporary file. Verify before promotion, reconcile after crashes and treat an unchanged successful result or a deliberate skip as complete.
4. A missing artifact can be restored without repeating unrelated work. Use stable caption document IDs. Reconcile pending Scriberr requests before resubmitting. If a remote service cannot resolve an ambiguous submission, flag it for review.
5. Make a reviewed output change the only reason for a media-server refresh. Use deduplicated events and keep local success independent of failed notifications. Count one logical outcome per operation in shared aggregates, even after retries.

## What we measured

One 1080p60 H.264 source with AAC audio. Three short cuts near 20%, 50% and 80% of the video. FFmpeg used x265 fast, CRF 24, two pool threads and one frame thread. Audio was copied. Sizes are rounded decimal MB. The timer covers encoding and muxing.

| Clip | Input MB | Output MB | Size change | Seconds |
| --- | ---: | ---: | ---: | ---: |
| 1 | 9.47 | 5.89 | -37.9% | 34.6 |
| 2 | 7.79 | 5.01 | -35.7% | 30.3 |
| 3 | 8.64 | 11.61 | +34.3% | 43.9 |
| Total | 25.90 | 22.51 | -13.1% | 108.8 |

Use total output bytes divided by total input bytes for a combined result. These cuts cannot establish full-file savings or visual quality. A separate full-file zlib trial on the same MP4 saved 0.3262% in a byte stream that would require decompression. The original was unchanged.

## Proposed rules

| Condition | Suggested action | Evidence needed |
| --- | --- | --- |
| No processing preference | Keep the download as received. Keep source quality selection independent. | Check upgrades and all existing profiles. |
| Channel marked Always archive | Preserve the original. Allow a separate manual preview. | Verify profile changes cannot remove protection. |
| Audio only, attached picture only, HDR or unsupported streams | Skip video conversion by default. | Add dedicated tests for each format. |
| HEVC or AV1 already present | Leave it alone by default. | Compare before adding any exception. |
| SDR H.264 | Compare CPU x265 and available hardware on identical clips. | Check motion, text, gradients, quiet scenes and playback on target clients. |
| Less than 15% saved or an output grows | Keep the original. Treat 15% as a trial threshold. | Validate on whole files. A sample can rule out a candidate but cannot authorize replacement. |
| Processing fails, a stream disappears or the result fails validation | Keep the original, explain the reason and allow manual retry. | Test interruptions, full disks, device failures, missing artwork and subtitle drift. |

Start with manual runs. Later, offer a global switch and channel choices of inherit, off or on. Show scheduling and device controls only when enabled. Limit concurrent jobs so playback and transcription still work. Keep work files outside media-server watch paths. Validate duration, seek behavior, resolution, frame count, audio tracks, captions, chapters and artwork. Retain the source through review. Keep the original filename and extension when compatible.

## How to review a recommendation

1. Take matching clips across several files and channels, including difficult scenes. Record input format, frame count and duration. Avoid inferring content categories from a single clip.
2. Compare CPU and GPU sequentially with the same inputs, CPU allowance and audio settings. Try several quality targets. CRF and NVENC CQ values are different scales. Report measured size, frames per second, wall time and [VMAF](https://ffmpeg.org/ffmpeg-filters.html#libvmaf) against the downloaded source. Exclude the scoring pass from encoder timing.
3. Compare similar visual quality first. Inspect weak sections and verify playback. If no quality setting is comparable, record that gap. Check whole files before recommending a default.
4. Record the number of independent sources, percentiles, failures, larger outputs and exceptions. Keep results from different test versions separate. A maintainer reviews any change to recommendations in a pull request.

## Local records and optional sharing

Keep raw before and after records on the server. Provider IDs, source IDs, hashes, file metadata and timestamps are useful for local duplicate detection and rollback. Exclude them from shared reports.

Start with a local report preview and manual export. A later **Share performance statistics** setting should start off. An administrator can enable periodic sharing and opt out at any time. Turning it off stops collection for sharing, cancels uploads and clears queued reports. Explain that published aggregates cannot be recalled. Keep playback, downloads and local recommendations available offline.

- Send only coarse aggregates such as codec pair, resolution and frame-rate bands, encoder family, preset, sample count, speed and size-change ranges, quality bands and broad failure categories. Report regressions too.
- Keep video, audio, captions, transcripts, prompts, titles, paths, hashes, usernames, endpoints, GPU identifiers, hardware serials, precise timestamps, stable installation IDs and raw errors out of the payload.
- Avoid promises of anonymity. A receiver can see network metadata. Minimize access logs, document retention and suppress sparse combinations. Keep raw submissions out of GitHub. Publish only reviewed summaries and rule changes.
- Test opt-out, offline operation, canceled retries, malformed reports and exclusion of identifying fields before introducing any receiver.

## Optional transcription

Try a locally configured Scriberr server for missing captions. Require separate approval for the destination and send only the selected audio track. Reuse a timed transcript when available. Track the job locally and check completion and transcript availability before importing. Translate timed segments into cues for ChannelVault's existing caption search and seek links. Keep source, language and model labels, preserve creator captions and skip existing matches on retries. Plain text without timestamps should remain a text transcript. Test time alignment and deletion on both services before scheduling jobs.

## HEVC benchmark on two NVIDIA cards and a CPU

Three matching SDR H.264 1080p60 gaming clips totaled 2,267 frames, or 37.78 seconds. Each encode copied the audio. All tests used the same host FFmpeg build (N-114308-g3fd047ee30). CPU x265 used a two-thread pool and one frame thread. NVIDIA used NVENC preset p5 with VBR target quality, no target bitrate and driver 580.196.07. Each hardware setting was timed once per clip.

| Encoder | Input MB | Output MB | Change | Seconds | FPS | VMAF |
|---|---:|---:|---:|---:|---:|---:|
| CPU x265 fast CRF 24 | 25.91 | 22.48 | -13.2% | 110.70 | 20.5 | 90.16 |
| RTX 3060 p5 CQ 21 | 25.91 | 63.01 | +143.2% | 9.74 | 232.7 | 97.81 |
| RTX 3060 p5 CQ 24 | 25.91 | 54.36 | +109.8% | 9.75 | 232.5 | 97.30 |
| RTX 3060 p5 CQ 27 | 25.91 | 40.08 | +54.7% | 9.75 | 232.4 | 95.81 |
| GTX 1650 p5 CQ 21 | 25.91 | 63.01 | +143.2% | 9.42 | 240.7 | 97.81 |
| GTX 1650 p5 CQ 24 | 25.91 | 54.36 | +109.8% | 9.42 | 240.6 | 97.30 |
| GTX 1650 p5 CQ 27 | 25.91 | 40.08 | +54.7% | 9.42 | 240.5 | 95.81 |

Negative size change means a smaller file. VMAF is frame-weighted against the downloaded input. The score pass ran separately in ChannelVault and is excluded from encode times. Source and output hashes matched all saved records. No original media was replaced.

These are results for one source. A single timing per clip does not establish which GPU is faster. A high score alone does not justify increasing storage. Compare actual playback on target clients before accepting any preset.

## Parallel bitrate trials

These tests used an isolated runner. The repository comparison tool still runs fixed quality settings. These results are suggestions for the next experiment, not automatic conversion rules.

Two GPUs encoded the same 30 clips at three target sizes. All 90 matching pairs had identical SHA-256 values. Each pair counts once toward quality and storage results. The 180 timings describe two devices under concurrent load.

| Target | Output from 121.74 MB | Actual savings | VMAF | Clips meeting target | Clips passing review | Videos passing all three cuts |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15% | 112.40 MB | 7.7% | 92.84 | 4/30 | 1/30 | 0/10 |
| 25% | 98.11 MB | 19.4% | 91.62 | 9/30 | 11/30 | 1/10 |
| 35% | 85.32 MB | 29.9% | 90.28 | 5/30 | 8/30 | 1/10 |

Meeting the target means the measured size reduction reached the requested percentage. Passing review means a clip saved at least 15% and scored at least 93 VMAF. These are provisional cutoffs. Even three passes only qualify a video for a whole-file test.

### Where to test next

Each group represents two videos, six cuts and one 25% target. Averages can hide a weak scene.

| Content | Actual savings | VMAF | Passing cuts | Next test |
| --- | ---: | ---: | ---: | --- |
| Interviews and commentary | 21.5% | 93.49 | 4/6 | Check motion and camera changes on longer samples. |
| Workshop and DIY | 16.4% | 93.32 | 3/6 | One video passed every cut at 25% and 35%. Test that file first. |
| Cooking | 20.4% | 92.61 | 2/6 | Check texture, steam and fast cuts. |
| Sleep and narration | 29.3% | 89.66 | 2/6 | Offer an optional audio copy where visuals are unnecessary. |
| Gaming | 14.6% | 90.54 | 0/6 | Keep the original. Check motion and small text before another trial. |

### Test method

- Ten 1080p SDR H.264 sources with AAC audio. Three short keyframe-aligned cuts per source near 20%, 50% and 80%. One decoder warning led to replacing a cut at 20% with a clean cut at 30%. The retained cuts totaled 370 seconds and 14,485 frames.
- For a requested fraction saved, subtract the requested bytes saved from the original video packet bytes. Multiply by eight and divide by video duration to estimate the video bitrate. Reject nonpositive budgets. Copy audio, preserve the frame size and cadence and measure the actual complete MP4 size. Short segments and keyframes can change how closely VBR follows that budget.
- Host FFmpeg N-114308-g3fd047ee30, NVIDIA driver 580.196.07, HEVC NVENC p5, hq, VBR, full-resolution multipass, 1.5 times target maximum rate and a buffer of two seconds of target bits. One job per GPU. Four separate scoring workers shared seven CPU cores. Encoding FPS excludes scoring.
- Compare frame-aligned decodes against the downloaded source using libvmaf, sampling every fifth frame. Compute aggregate savings from byte totals and weight mean quality by frame count. Evaluate suspected weak points at full frame rate and inspect playback before deciding. Different methods, software versions and source mixes need separate baselines.
- Across the three targets the RTX 3060 produced 206 to 208 fps and the GTX 1650 produced 215 to 218 fps. This is one simultaneous run. The results do not establish a hardware ranking.

### Scheduling and future evidence

- Select only devices that pass a real encoder test. Use a separate queue for captioning. Reserve GPU memory for speech recognition and active playback, cap parallelism per device and limit the CPU used for scoring. When telemetry is unavailable, pause automatic dispatch. Allow a manual test on an independently verified device.
- Track unique source count, tested duration, bytes saved, quality, speed, growth rate, errors and the number of complete sources passing. Group by input characteristics, operation, encoder and settings. Include failed conversions and files that grew. Do not count retries as additional evidence.
- Treat a source with a usable caption file but no indexed cues as a reindex candidate. Check embedded and external tracks before generating speech captions. Check for speech first, preserve existing tracks and label generated captions. Keep speaker identification optional.
- Retain detailed records locally. This table omits file names, titles, channel identifiers, machine identifiers and hashes. No external reporting is required.
