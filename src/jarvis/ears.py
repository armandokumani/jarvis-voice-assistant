"""Feature 1: "hey jarvis" wake word (openWakeWord), end of speech (Silero VAD), transcription (faster-whisper)."""

import logging
import queue
import threading
import time

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel
from openwakeword.model import Model as WakeModel
from openwakeword.vad import VAD

from .config import CFG, MODELS

log = logging.getLogger("jarvis.ears")

RATE = 16000
FRAME = 1280  # 80 ms, what openWakeWord expects


class Ears:
    def __init__(self):
        self.threshold = CFG["voice"]["wake_threshold"]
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
        """Block until "hey jarvis" is heard or the hotkey is pressed ("wake" / "hotkey").
        With `stop`, give up and return None as soon as stop() is true (used while Jarvis is talking)."""
        self.wake.reset()
        self._drain()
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

    def record_command(self, wait_start: float | None = 4.0, end_silence=0.8, max_len=15.0) -> np.ndarray | None:
        """Record one utterance, from when speech starts until the speaker pauses.
        None if nobody speaks within `wait_start` seconds (None = wait as long as it takes) or the mic is muted."""
        self.vad.reset_states()
        before: list[np.ndarray] = []  # the last few frames before speech, so the first word isn't clipped
        frames: list[np.ndarray] = []
        started, silent, t0 = 0.0, 0.0, time.time()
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

    def transcribe(self, audio: np.ndarray) -> str:
        t = time.time()
        segments, _ = self.stt.transcribe(audio.astype(np.float32) / 32768, language="en", beam_size=1,
                                          initial_prompt="Hey Jarvis.", condition_on_previous_text=False,
                                          without_timestamps=True)
        text = " ".join(s.text for s in segments).strip()
        log.info("heard %r in %.2fs", text, time.time() - t)
        return text
