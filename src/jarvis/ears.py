"""Feature 1: "hey jarvis" wake word (openWakeWord), end of speech (Silero VAD), transcription (faster-whisper)."""

import difflib
import logging
import queue
import re
import threading
import time

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel
from openwakeword.model import Model as WakeModel
from openwakeword.vad import VAD

from .config import CFG, MODELS

log = logging.getLogger("jarvis.ears")

# Words Whisper should expect (it otherwise writes "Jarvis" as "Travis", "eClass" as "e-class", ...).
HOTWORDS = ("Jarvis Obsidian eClass Gmail Chrome Brave Spotify YouTube GitHub VS Code Claude Ollama "
            "Athens Piraeus thesis Pomodoro screenshot")

RATE = 16000
FRAME = 1280  # 80 ms, what openWakeWord expects


# Other ways to wake Jarvis besides "hey jarvis": "jarvis", "wake up jarvis", "good evening jarvis",
# "jarvis, open chrome", or a bare greeting like "good evening" or "I'm home". "Jarvis" in the middle of a
# sentence ("Travis and Jarvis went out") doesn't count.
GREETING = r"(?:hey|hi|hello|ok|okay|yo|wake up|good (?:morning|afternoon|evening)|you there|are you there)"
WAKE_PHRASE = re.compile(rf"^(?:{GREETING}[\s,]*)?jarvis\b|\bjarvis$|^(?:wake up|good (?:morning|afternoon|evening)|i'?m (?:home|back))$", re.I)
# Only a wake-up, no request in it: Jarvis just starts listening.
JUST_WAKE = re.compile(r"^(?:(?:hey|hi|hello|ok|okay|yo|wake up|you there|are you there)[\s,]*)*(?:jarvis)?[\s,]*(?:wake up|you there|are you there)?$", re.I)


def wake_phrase(text: str) -> bool:
    return bool(WAKE_PHRASE.search(text.strip(" .,!?")))


HUSH_WORDS = {"stop", "wait", "quiet", "shush", "enough", "jarvis", "cancel", "pause", "nevermind"}


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower().replace("never mind", "nevermind"))


def _letters(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def echo_similarity(heard: str, saying: str) -> float:
    """How closely `heard` spells some stretch of `saying` (0..1). Whisper mishears the echo
    ("overcast" -> "over count") but it still *sounds* like Jarvis's sentence, so the letters stay close."""
    h, r = _letters(heard), _letters(saying)
    if not h or not r:
        return 0.0
    if len(h) >= len(r):
        return difflib.SequenceMatcher(None, h, r).ratio()
    return max(difflib.SequenceMatcher(None, h, r[i:i + len(h) + 4]).ratio() for i in range(0, len(r) - len(h) + 1, 2))


def is_interruption(heard: str, saying: str) -> str | None:
    """Is `heard` (a transcript of the mic while Jarvis talks) the user, or just Jarvis's own echo?
    "hush" for stop/wait words, "talk" for other words that don't sound like Jarvis's sentence, else None.
    Measured on simulated echo: echo scores 0.69 and up, the user talking 0.50 and below."""
    if HUSH_WORDS & (set(words(heard)) - set(words(saying))):
        return "hush"
    if len(_letters(heard)) >= 8 and echo_similarity(heard, saying) < 0.6:
        return "talk"
    return None


class ClapDetector:
    """Two sharp claps, 0.15 to 0.8 s apart.

    A clap is a 10 ms block that is suddenly much louder than the room, rich in high frequencies,
    and mostly gone 60 ms later. Speech and music stay loud for longer, so they don't count."""

    BLOCK = RATE // 100  # 10 ms

    def __init__(self):
        self.floor = 200.0  # loudness of the room (int16 RMS), followed slowly
        self.prev = 0.0
        self.t = 0.0  # seconds of audio seen
        self.candidate: tuple[float, float] | None = None  # (time, loudness) of a sharp onset
        self.claps: list[float] = []

    def feed(self, frame: np.ndarray) -> bool:
        """True when this frame completes a double clap."""
        x = frame.astype(np.float32)
        for i in range(0, len(x), self.BLOCK):
            b = x[i:i + self.BLOCK]
            rms = float(np.sqrt(np.mean(b ** 2)))
            self.t += len(b) / RATE
            if self.candidate:
                t0, peak = self.candidate
                if self.t - t0 >= 0.06:
                    self.candidate = None
                    if rms < peak * 0.3:
                        log.debug("clap at %.2fs (peak %.0f, room %.0f)", t0, peak, self.floor)
                        self.claps = [c for c in self.claps if t0 - c <= 0.8] + [t0]
                        if any(0.15 <= t0 - c <= 0.8 for c in self.claps[:-1]):
                            self.claps = []
                            return True
            elif rms > max(8 * self.floor, 2000) and rms > 5 * self.prev:
                bright = float(np.sum(np.diff(b) ** 2) / (np.sum(b ** 2) + 1e-9))  # ~2 for white noise, ~0 for a hum
                if bright > 0.3:
                    self.candidate = (self.t, rms)
            if not self.candidate:
                self.floor = 0.995 * self.floor + 0.005 * min(max(rms, 30.0), 3 * self.floor)
            self.prev = rms
        return False


class Ears:
    def __init__(self):
        self.threshold = CFG["voice"]["wake_threshold"]
        self.clap = ClapDetector() if CFG.get("clap", {}).get("enabled", True) else None
        self.wake = WakeModel(wakeword_models=["hey_jarvis"], inference_framework="onnx")
        self.vad = VAD()
        self.stt = WhisperModel(CFG["voice"]["stt_model"], device="cpu", compute_type="int8", cpu_threads=8,
                                download_root=str(MODELS / "whisper"))
        self.frames: queue.Queue[np.ndarray] = queue.Queue()
        self.hotkey = threading.Event()  # set by push-to-talk
        self.muted = False
        self.level = 0.0  # loudness of the latest frame, 0..1, for the dashboard meter
        device = CFG["voice"].get("input_device") or None  # part of the device name, empty = Windows default
        self.stream = sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME,
                                     device=device, callback=self._on_audio)
        self.stream.start()

    def _on_audio(self, data, *_):
        frame = data[:, 0].copy()
        self.level = min(1.0, float(np.sqrt(np.mean(frame.astype(np.float32) ** 2))) / 3000)
        self.frames.put(frame)

    def _drain(self):
        while not self.frames.empty():
            self.frames.get_nowait()

    def wait_for_wake(self, stop=None) -> str | None:
        """Block until "hey jarvis", a double clap, the hotkey, or another wake phrase
        ("wake" / "clap" / "hotkey" / "phrase"; for "phrase" the words are in `self.wake_text`).
        With `stop`, give up and return None as soon as stop() is true (used while Jarvis is talking;
        claps and phrases are ignored then)."""
        self.wake.reset()
        self.vad.reset_states()
        self._drain()
        clap = self.clap if stop is None else None
        phrases = stop is None and CFG["voice"].get("wake_phrases", True)
        before: list[np.ndarray] = []  # a little audio before speech starts, so "Jarvis" isn't clipped
        said: list[np.ndarray] = []  # the phrase being spoken
        quiet, too_long = 0, False
        while True:
            if self.hotkey.is_set():
                self.hotkey.clear()
                return "hotkey"
            if stop and stop():
                return None
            try:
                frame = self.frames.get(timeout=0.1)
            except queue.Empty:
                continue
            if self.muted:
                continue
            score = max(self.wake.predict(frame).values())
            if score >= self.threshold:
                log.info("wake word, score %.2f", score)
                return "wake"
            if clap and clap.feed(frame):
                log.info("double clap")
                return "clap"
            if not phrases:
                continue
            # A short phrase followed by a pause is transcribed and checked (about 0.4 s of CPU per phrase).
            speech = self.vad.predict(frame, frame_size=640) > 0.5
            if not said and not speech:
                before = (before + [frame])[-3:]
                continue
            if not said:
                said = list(before)
            too_long = too_long or len(said) > 75  # over 6 s: someone talking, not calling Jarvis
            if not too_long:
                said.append(frame)
            quiet = 0 if speech else quiet + 1
            if quiet >= 6:  # a 0.5 s pause ends the phrase
                if not too_long and len(said) - quiet >= 4:
                    text = self.transcribe(np.concatenate(said), quiet=True, hints=False)
                    if wake_phrase(text):
                        log.info("wake phrase %r", text)
                        self.wake_text = text
                        return "phrase"
                said, quiet, too_long = [], 0, False
                before = []

    def listen_while_speaking(self, mouth) -> str | list[np.ndarray] | None:
        """While Jarvis talks, watch for an interruption.
        Returns "wake" (wake word or hotkey), the frames of the user's speech so far (they started talking
        over Jarvis), or None once Jarvis has finished.

        Every ~0.6 s with voice in the mic, the last 1.6 s are transcribed and compared with what Jarvis is
        saying (see is_interruption). That tells the user apart from the echo at any speaker volume."""
        self.wake.reset()
        self.vad.reset_states()
        self._drain()
        recent: list[np.ndarray] = []
        voiced: list[float] = []
        since_check, strikes = 0, 0
        while mouth.speaking:
            if self.hotkey.is_set():
                self.hotkey.clear()
                return "wake"
            try:
                frame = self.frames.get(timeout=0.1)
            except queue.Empty:
                continue
            if self.muted:
                continue
            recent = (recent + [frame])[-20:]
            if max(self.wake.predict(frame).values()) >= self.threshold:
                return "wake"
            if not self.barge_in:
                continue
            voiced = (voiced + [self.vad.predict(frame, frame_size=640)])[-8:]
            since_check += 1
            if since_check >= 8 and len(recent) >= 12 and np.mean(voiced) > 0.4:
                since_check = 0
                heard = self.transcribe(np.concatenate(recent), quiet=True)
                kind = is_interruption(heard, mouth.saying)
                # Whisper sometimes hallucinates a phrase from a clipped word of echo; that doesn't repeat,
                # but a person talking does, so plain talk has to show up in two checks in a row.
                strikes = strikes + 1 if kind == "talk" else 0
                if kind == "hush" or strikes >= 2:
                    log.info("barge-in: heard %r while saying %r", heard, mouth.saying[:80])
                    return recent
        return None

    @property
    def barge_in(self) -> bool:
        return CFG["voice"].get("barge_in", True)

    def record_command(self, wait_start: float | None = 4.0, end_silence=0.8, max_len=15.0,
                       prefix: list[np.ndarray] | None = None) -> np.ndarray | None:
        """Record one utterance, from when speech starts until the speaker pauses.
        None if nobody speaks within `wait_start` seconds (None = wait as long as it takes) or the mic is muted.
        `prefix`: speech already heard (an interruption), so recording continues from there."""
        self.vad.reset_states()
        before: list[np.ndarray] = []  # the last few frames before speech, so the first word isn't clipped
        frames: list[np.ndarray] = list(prefix or [])
        started, silent, t0 = (time.time() if prefix else 0.0), 0.0, time.time()
        while True:
            if self.muted:
                return None
            try:
                frame = self.frames.get(timeout=0.2)
            except queue.Empty:
                frame = None
            if frame is not None:
                speech = self.vad.predict(frame, frame_size=640) > 0.5
                if not started:
                    before = (before + [frame])[-4:]
                    if speech:
                        started, frames = time.time(), list(before)
                else:
                    frames.append(frame)
                    silent = 0.0 if speech else silent + FRAME / RATE
                    if silent >= end_silence or time.time() - started > max_len:
                        return np.concatenate(frames)
            if not started and wait_start is not None and time.time() - t0 > wait_start:
                return None

    def transcribe(self, audio: np.ndarray, quiet: bool = False, hints: bool = True) -> str:
        """`hints=False` for spotting wake phrases: told to expect "Jarvis", Whisper hears it in "harvest";
        without hints it still writes "Jarvis" right (24/24 on synthetic voices) and never invents it."""
        t = time.time()
        extra = {"initial_prompt": "Hey Jarvis.", "hotwords": HOTWORDS} if hints else {}
        segments, _ = self.stt.transcribe(audio.astype(np.float32) / 32768, language="en", beam_size=1,
                                          condition_on_previous_text=False, without_timestamps=True, **extra)
        # Low-confidence segments are usually Whisper inventing words from noise or a clipped syllable.
        text = " ".join(s.text for s in segments if s.avg_logprob > -1.0 and s.no_speech_prob < 0.6).strip()
        if not quiet:
            log.info("heard %r in %.2fs", text, time.time() - t)
        return text
