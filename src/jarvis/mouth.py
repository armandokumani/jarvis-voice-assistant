"""Feature 2: Kokoro text-to-speech, sentence by sentence, interruptible.

One thread synthesizes sentences, another plays them through a stream that stays open, written in
50 ms chunks so an interrupt takes effect almost at once. Each reply belongs to a "generation";
interrupting bumps it, and audio from an old generation is thrown away.
"""

import queue
import re
import threading
from typing import Callable

import numpy as np
import sounddevice as sd
from kokoro_onnx import Kokoro

from .config import CFG, MODELS

SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
RATE = 24000  # Kokoro's output rate
CHUNK = RATE // 20


class Mouth:
    def __init__(self, on_state: Callable[[bool], None] = lambda speaking: None):
        self.tts = Kokoro(str(MODELS / "kokoro-v1.0.onnx"), str(MODELS / "voices-v1.0.bin"))
        self.voice, self.speed = CFG["voice"]["voice"], CFG["voice"]["speed"]
        self.on_state = on_state
        self.gen = 0
        self.lines: queue.Queue[tuple[int, str]] = queue.Queue()
        self.audio: queue.Queue[tuple[int, np.ndarray]] = queue.Queue()
        self.busy = 0  # sentences queued, being synthesized, or playing
        self.saying = ""  # everything in the current reply, so the ears can recognise their own echo
        self.level = 0.0  # loudness of the chunk playing now, for the dashboard
        self.lock = threading.Lock()
        self._synth("Ready.")  # the first synthesis is slow, so do it before anyone is waiting
        self.out = sd.OutputStream(samplerate=RATE, channels=1, dtype="float32")
        self.out.start()
        threading.Thread(target=self._synth_loop, daemon=True, name="mouth-synth").start()
        threading.Thread(target=self._play_loop, daemon=True, name="mouth-play").start()

    @property
    def speaking(self) -> bool:
        return self.busy > 0

    def _synth(self, text: str) -> np.ndarray:
        samples, _ = self.tts.create(text, voice=self.voice, speed=self.speed, lang="en-gb")
        return samples.astype(np.float32)

    def _count(self, n: int):
        with self.lock:
            was = self.busy > 0
            self.busy = max(0, self.busy + n)
            now = self.busy > 0
        if was != now:
            self.on_state(now)

    def say(self, text: str):
        """Queue text to be spoken. Returns at once."""
        self.saying = (self.saying + " " + text).strip() if self.speaking else text
        for s in SENTENCE_END.split(text.strip()):
            if s:
                self._count(1)
                self.lines.put((self.gen, s))

    def interrupt(self):
        """Stop talking now and drop everything queued."""
        self.gen += 1
        for q in (self.lines, self.audio):
            while True:
                try:
                    q.get_nowait()
                    self._count(-1)
                except queue.Empty:
                    break

    def _synth_loop(self):
        while True:
            gen, text = self.lines.get()
            if gen != self.gen:
                self._count(-1)
                continue
            audio = self._synth(text)
            if gen == self.gen:
                self.audio.put((gen, audio))
            else:
                self._count(-1)

    def _play_loop(self):
        while True:
            gen, audio = self.audio.get()
            for i in range(0, len(audio), CHUNK):
                if gen != self.gen:
                    break
                chunk = audio[i:i + CHUNK]
                self.level = float(np.sqrt(np.mean(chunk ** 2)))
                self.out.write(chunk.reshape(-1, 1))
            self.level = 0.0
            self._count(-1)
