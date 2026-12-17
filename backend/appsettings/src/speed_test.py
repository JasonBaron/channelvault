"""An on-demand sample of the server's incoming network speed."""

from time import monotonic

import requests

SAMPLE_BYTES = 25_000_000
SAMPLE_URL = "https://speed.cloudflare.com/__down"
CHUNK_BYTES = 64 * 1024


def measure_download() -> dict:
    """Time one HTTPS stream, excluding setup and the first chunk."""
    with requests.get(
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
            if size + warmup >= SAMPLE_BYTES or elapsed >= 8:
                break

    if (
        not size
        or elapsed <= 0
        or (size + warmup != SAMPLE_BYTES and elapsed < 8)
    ):
        raise requests.RequestException("Incomplete speed sample")
    return {
        "mbps": round(size * 8 / elapsed / 1_000_000, 3),
        "bytes_measured": size,
        "seconds": round(elapsed, 4),
    }
