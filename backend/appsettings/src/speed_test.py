"""Measure incoming throughput over two bounded HTTPS transfers."""

from statistics import mean
from time import monotonic

import requests

SAMPLE_BYTES = 25_000_000
SAMPLE_URL = "https://speed.cloudflare.com/__down"
CHUNK_BYTES = 64 * 1024
SAMPLE_SECONDS = 3
SAMPLE_COUNT = 2


_MESSAGES = {
    "timeout": "Cloudflare timed out.",
    "tls": "The TLS connection to Cloudflare failed.",
    "connection": "The server could not maintain a connection to Cloudflare.",
    "compressed": "Cloudflare returned compressed data.",
    "type": "Cloudflare did not return binary data.",
    "transfer": "The Cloudflare transfer failed.",
}


class SpeedTestFailure(requests.RequestException):
    """Format only known failures and numeric measurements for display."""

    def __init__(self, code, number=None, sample=None):
        self.code = code
        self.number = number
        self.sample = sample
        super().__init__(self.public_message)

    @property
    def public_message(self):
        reason = _MESSAGES.get(self.code, _MESSAGES["transfer"])
        if self.code == "http" and type(self.number) is int:
            reason = f"Cloudflare returned HTTP {self.number}."
        if self.code == "short" and type(self.number) is int:
            reason = (
                f"Incomplete response ({self.number:,} of "
                f"{SAMPLE_BYTES:,} bytes)."
            )
        if type(self.sample) is not int:
            return reason
        prefix = f"Sample {self.sample} of {SAMPLE_COUNT}"
        if self.code == "slow":
            return f"{prefix} was too slow."
        return f"{prefix} failed. {reason}"


def _failure(exc, sample):
    """Never include upstream text, request URLs or proxy credentials."""
    if isinstance(exc, SpeedTestFailure):
        return SpeedTestFailure(exc.code, exc.number, sample)
    if isinstance(exc, requests.Timeout):
        return SpeedTestFailure("timeout", sample=sample)
    if isinstance(exc, requests.exceptions.SSLError):
        return SpeedTestFailure("tls", sample=sample)
    if isinstance(exc, requests.ConnectionError):
        return SpeedTestFailure("connection", sample=sample)
    return SpeedTestFailure("transfer", sample=sample)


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
            raise SpeedTestFailure("http", response.status_code)
        if response.headers.get("Content-Encoding", "identity") != "identity":
            raise SpeedTestFailure("compressed")
        media = response.headers.get("Content-Type", "").split(";")[0]
        if media and media.strip().lower() != "application/octet-stream":
            raise SpeedTestFailure("type")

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
        raise SpeedTestFailure("short", size + warmup)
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
                raise _failure(exc, index) from exc
            rate = round(size * 8 / elapsed / 1_000_000, 3)
            if rate <= 0:
                raise SpeedTestFailure("slow", sample=index)
            total_bytes += size
            total_seconds += elapsed
            samples.append(rate)

    return {
        "mbps": round(mean(samples), 3),
        "samples_mbps": samples,
        "bytes_measured": total_bytes,
        "seconds": round(total_seconds, 4),
    }
