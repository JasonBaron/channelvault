"""Measure incoming throughput over two bounded HTTPS transfers."""

from statistics import mean
from time import monotonic

import requests

SAMPLE_BYTES = 25_000_000
SAMPLE_URL = "https://speed.cloudflare.com/__down"
CHUNK_BYTES = 64 * 1024
SAMPLE_SECONDS = 3
SAMPLE_COUNT = 2


class SpeedTestFailure(requests.RequestException):
    """Only include local diagnostics suitable for the UI and logs."""


def _reason(exc):
    """Never include upstream text, request URLs or proxy credentials."""
    if isinstance(exc, SpeedTestFailure):
        return str(exc)
    if isinstance(exc, requests.Timeout):
        return "Cloudflare timed out."
    if isinstance(exc, requests.exceptions.SSLError):
        return "The TLS connection to Cloudflare failed."
    if isinstance(exc, requests.ConnectionError):
        return "The server could not maintain a connection to Cloudflare."
    return "The Cloudflare transfer failed."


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
        if response.status_code != 200:
            raise SpeedTestFailure(
                f"Cloudflare returned HTTP {response.status_code}."
            )
        if response.headers.get("Content-Encoding", "identity") != "identity":
            raise SpeedTestFailure("Cloudflare returned compressed data.")
        media = response.headers.get("Content-Type", "").split(";")[0]
        if media and media.strip().lower() != "application/octet-stream":
            raise SpeedTestFailure("Cloudflare did not return binary data.")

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
        raise SpeedTestFailure(
            "Incomplete response "
            f"({size + warmup:,} of {SAMPLE_BYTES:,} bytes)."
        )
    return size, elapsed


def measure_download() -> dict:
    """Return the average rate and totals for measured bytes and seconds."""
    samples = []
    total_bytes = 0
    total_seconds = 0.0
    with requests.Session() as session:
        for index in range(1, SAMPLE_COUNT + 1):
            try:
                size, elapsed = _sample(session)
            except requests.RequestException as exc:
                raise SpeedTestFailure(
                    f"Sample {index} of {SAMPLE_COUNT} failed. {_reason(exc)}"
                ) from exc
            rate = round(size * 8 / elapsed / 1_000_000, 3)
            if rate <= 0:
                raise SpeedTestFailure(
                    f"Sample {index} of {SAMPLE_COUNT} was too slow."
                )
            total_bytes += size
            total_seconds += elapsed
            samples.append(rate)

    return {
        "mbps": round(mean(samples), 3),
        "samples_mbps": samples,
        "bytes_measured": total_bytes,
        "seconds": round(total_seconds, 4),
    }
