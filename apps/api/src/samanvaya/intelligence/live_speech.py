"""Fixed, transcript-verified refusal clips recorded in the same native voice."""
from functools import lru_cache
from pathlib import Path

VOICE = "Aoede"


@lru_cache(maxsize=3)
def fixed_audio(reason: str) -> bytes:
    if reason not in ("trade", "redirect", "retry"):
        raise ValueError("Unknown refusal")
    return (Path(__file__).parent / "speech" / f"{reason}.pcm").read_bytes()
