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
        self.stream = sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME,
                                     callback=lambda data, *_: self.frames.put(data[:, 0].copy()))
        self.stream.start()

    def _drain(self):
        while not self.frames.empty():
            self.frames.get_nowait()

    def wait_for_wake(self) -> str:
        """Block until "hey jarvis" is heard or the hotkey is pressed. Returns "wake" or "hotkey"."""
        self.wake.reset()
        self._drain()
        while True:
            if self.hotkey.is_set():
                self.hotkey.clear()
                return "hotkey"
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

    def record_command(self, wait_start=4.0, end_silence=0.8, max_len=12.0) -> np.ndarray | None:
        """Record from now until the speaker stops. None if nobody speaks within `wait_start` seconds."""
        self.vad.reset_states()
        frames, started, silent, t0 = [], False, 0.0, time.time()
        while time.time() - t0 < max_len:
            try:
                frame = self.frames.get(timeout=0.5)
            except queue.Empty:
                continue
            frames.append(frame)
            speech = self.vad.predict(frame, frame_size=640) > 0.5
            if speech:
                started, silent = True, 0.0
            elif started:
                silent += FRAME / RATE
                if silent >= end_silence:
                    break
            elif time.time() - t0 > wait_start:
                return None
        return np.concatenate(frames) if started else None

    def transcribe(self, audio: np.ndarray) -> str:
        t = time.time()
        segments, _ = self.stt.transcribe(audio.astype(np.float32) / 32768, language="en", beam_size=1,
                                          initial_prompt="Hey Jarvis.", condition_on_previous_text=False,
                                          without_timestamps=True)
        text = " ".join(s.text for s in segments).strip()
        log.info("heard %r in %.2fs", text, time.time() - t)
        return text
