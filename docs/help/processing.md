# Media processing

Open **Processing** to plan preview generation and compare short compression trials. Keep original files while testing. A trial result is an estimate for the chosen sample.

## Start with one video

1. An administrator can enable compression trials under [Application → Experimental features](application.md#snapshots-and-experimental-features).
2. Under **Hardware**, select a usable device. CPU uses x265. NVIDIA requires a compatible GPU, working host drivers and access from the container. Choose **Automatic** when you do not need a particular device.
3. Search for a library video and choose a suggested profile. **Show types and default profiles** changes suggestions. Tags are checked before categories.
4. Follow the trial queue, then review the clips and estimated size or quality before making any decision. Reference recommendations are separate from your own results.

## Control when it runs

**Overnight Planner** uses the server clock and the days a window starts. A Monday 23:00 to 07:00 window includes Tuesday morning. Scheduling starts off. Turning scheduling off can release waiting trials. A running batch may finish after the window. The [video download schedule](scheduling.md) is independent.

Choose up to three parallel trials, one per device. **Planned batches** previews the order. Estimates depend on earlier local timings. Save changes or discard the draft.

**Timeline previews** generates images for seeking. Enable CPU in the planner first. Check preview history and keep at least 2 GiB free on the cache volume.

[Hardware, scheduling and troubleshooting](../media-processing.md) · [Media optimization](../media-optimization.md)

[All help pages](README.md)
