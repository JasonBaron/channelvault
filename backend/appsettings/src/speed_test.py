"""Measure incoming throughput over three bounded HTTPS transfers."""

from statistics import median
from time import monotonic

import requests

SAMPLE_BYTES = 100_000_000
SAMPLE_URL = "https://speed.cloudflare.com/__down"
CHUNK_BYTES = 64 * 1024
SAMPLE_SECONDS = 3
SAMPLE_COUNT = 3


def _sample(session: requests.Session) -> tuple[int, float]:
    """Skip connection setup and the first chunk of each response."""
    with session.get(
        SAMPLE_URL,
        params={"bytes": SAMPLE_BYTES},
        headers={"Accept-Encoding": "identity", "Cache-Control": "no-cache"},
        timeout=(3, 3),
        stream=True,
        allow_redirects=False,
    ) as response:
        if (
            response.status_code != 200
            or response.headers.get("Content-Encoding", "identity")
            != "identity"
        ):
            raise requests.RequestException("Unexpected test response")

        chunks = response.iter_content(chunk_size=CHUNK_BYTES)
        warmup = len(next(chunks, b""))
        start = monotonic()
        size = 0
        elapsed = 0.0
        for chunk in chunks:
            size += len(chunk)
            elapsed = monotonic() - start
            if size + warmup >= SAMPLE_BYTES or elapsed >= SAMPLE_SECONDS:
                break

    if (
        not size
        or elapsed <= 0
        or (size + warmup != SAMPLE_BYTES and elapsed < SAMPLE_SECONDS)
    ):
        raise requests.RequestException("Incomplete speed sample")
    return size, elapsed


def measure_download() -> dict:
    """Return the median rate and totals for measured bytes and seconds."""
    samples = []
    total_bytes = 0
    total_seconds = 0.0
    with requests.Session() as session:
        for _ in range(SAMPLE_COUNT):
            size, elapsed = _sample(session)
            total_bytes += size
            total_seconds += elapsed
            samples.append(round(size * 8 / elapsed / 1_000_000, 3))

    return {
        "mbps": median(samples),
        "samples_mbps": samples,
        "bytes_measured": total_bytes,
        "seconds": round(total_seconds, 4),
    }
