import numpy as np

from jarvis.ears import FRAME, RATE, ClapDetector

rng = np.random.default_rng(0)


def silence(s: float) -> np.ndarray:
    return rng.normal(0, 60, int(s * RATE))


def clap(loud: float = 12000) -> np.ndarray:
    t = np.arange(int(0.25 * RATE)) / RATE
    # a sharp broadband burst, then a quiet room echo
    return rng.normal(0, 1, t.size) * (loud * np.exp(-t / 0.006) + loud * 0.04 * np.exp(-t / 0.08))


def syllables(n: int, loud: float = 9000) -> np.ndarray:
    """Voice-like: a 140 Hz buzz with harmonics, in 220 ms syllables that start with a 't' burst."""
    out = []
    for _ in range(n):
        t = np.arange(int(0.22 * RATE)) / RATE
        voice = sum(np.sin(2 * np.pi * 140 * k * t) / k for k in range(1, 8)) * loud * np.minimum(1, t / 0.02)
        voice[:80] += rng.normal(0, loud, 80)  # the plosive
        out += [voice, silence(0.08)]
    return np.concatenate(out)


def thud(loud: float = 12000) -> np.ndarray:
    t = np.arange(int(0.2 * RATE)) / RATE
    return np.sin(2 * np.pi * 90 * t) * loud * np.exp(-t / 0.03)


def detects(*parts) -> bool:
    audio = np.clip(np.concatenate([silence(1.0), *parts, silence(0.5)]), -32768, 32767).astype(np.int16)
    d = ClapDetector()
    return any(d.feed(audio[i:i + FRAME]) for i in range(0, len(audio) - FRAME + 1, FRAME))


def test_double_clap_wakes():
    assert detects(clap(), silence(0.15), clap())
    assert detects(clap(5000), silence(0.4), clap(5000))


def test_single_clap_does_not():
    assert not detects(clap())


def test_claps_too_far_apart_do_not():
    assert not detects(clap(), silence(1.2), clap())


def test_speech_does_not():
    assert not detects(syllables(12))


def test_knocks_do_not():
    assert not detects(thud(), silence(0.2), thud())
