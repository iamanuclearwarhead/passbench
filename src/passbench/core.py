"""Privacy-conscious typing benchmark primitives."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import statistics
import time
from dataclasses import dataclass

SCRYPT_N = 1 << 15
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_MAXMEM = 128 * 1024 * 1024


def verifier(text: str, salt: bytes) -> bytes:
    return hashlib.scrypt(text.encode("utf-8"), salt=salt, n=SCRYPT_N,
                          r=SCRYPT_R, p=SCRYPT_P, maxmem=SCRYPT_MAXMEM)


def verify(text: str, salt_hex: str, digest_hex: str) -> bool:
    try:
        expected = bytes.fromhex(digest_hex)
        actual = verifier(text, bytes.fromhex(salt_hex))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def new_verifier(text: str) -> tuple[str, str]:
    salt = secrets.token_bytes(32)
    return salt.hex(), verifier(text, salt).hex()


@dataclass(frozen=True)
class Result:
    elapsed: float
    characters: int
    wpm: float
    cps: float
    corrections: int
    timestamp: float


def result(start: float, end: float, characters: int, corrections: int) -> Result:
    elapsed = max(end - start, 1e-9)
    # Conventional five-character word; only inter-character intervals are timed.
    cps = max(characters - 1, 0) / elapsed
    return Result(elapsed, characters, cps * 12, cps, corrections, time.time())


def summarize(rows: list[dict]) -> dict[str, float | int]:
    if not rows:
        return {"count": 0, "fastest": 0, "slowest": 0, "mean": 0,
                "median": 0, "average_wpm": 0, "peak_wpm": 0,
                "wpm_stddev": 0, "accuracy": 0, "corrections": 0}
    times = [float(x["elapsed"]) for x in rows]
    speeds = [float(x["wpm"]) for x in rows]
    return {"count": len(rows), "fastest": min(times), "slowest": max(times),
            "mean": statistics.mean(times), "median": statistics.median(times),
            "average_wpm": statistics.mean(speeds), "peak_wpm": max(speeds),
            "wpm_stddev": statistics.pstdev(speeds) if len(speeds) > 1 else 0.0,
            "corrections": sum(int(x["corrections"]) for x in rows)}
