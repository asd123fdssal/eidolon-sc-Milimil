"""On-device Whisper transcription for the microphone side of calls."""

import asyncio
from collections.abc import AsyncGenerator
from functools import cache
from threading import Lock
from typing import TYPE_CHECKING

import numpy as np
from pipecat.frames.frames import (
    Frame,
    ProposedUserStartedSpeakingFrame,
    ProposedUserStoppedSpeakingFrame,
    StartFrame,
    TranscriptionFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.services.settings import STTSettings
from pipecat.services.stt_service import SegmentedSTTService
from pipecat.utils.time import time_now_iso8601

if TYPE_CHECKING:
    from faster_whisper import WhisperModel

SAMPLE_RATE = 16000
FOLLOW_ON_TIMEOUT = 5.0
_model_lock = Lock()


@cache
def _load(model: str) -> "WhisperModel":
    from faster_whisper import WhisperModel

    return WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=4)


def load_model(name: str) -> "WhisperModel":
    with _model_lock:
        return _load(name)


def _transcribe(model: "WhisperModel", pcm: bytes) -> str:
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    segments, _ = model.transcribe(samples, beam_size=3, condition_on_previous_text=False)
    return " ".join(segment.text.strip() for segment in segments if segment.text.strip())


class LocalWhisperSTT(SegmentedSTTService):
    """Recognize completed VAD segments and signal barge-in at speech onset."""

    def __init__(self, model: str) -> None:
        super().__init__(sample_rate=SAMPLE_RATE, settings=STTSettings(model=model, language=None))
        self._model_name = model
        self._whisper: WhisperModel | None = None

    @property
    def wants_wav_segments(self) -> bool:
        return False

    async def start(self, frame: StartFrame) -> None:
        await super().start(frame)
        try:
            self._whisper = await asyncio.to_thread(load_model, self._model_name)
        except Exception as exc:
            await self.push_error("Could not load the local Whisper model", exc,
                                  force_treat_as_permanent=True)

    async def _handle_user_started_speaking(self, frame: VADUserStartedSpeakingFrame) -> None:
        await super()._handle_user_started_speaking(frame)
        await self.broadcast_frame(ProposedUserStartedSpeakingFrame)

    async def _handle_user_stopped_speaking(self, frame: VADUserStoppedSpeakingFrame) -> None:
        await self.broadcast_frame(ProposedUserStoppedSpeakingFrame)
        await super()._handle_user_stopped_speaking(frame)

    async def run_stt(self, audio: bytes) -> AsyncGenerator[Frame, None]:
        assert self._whisper is not None
        text = await asyncio.to_thread(_transcribe, self._whisper, audio)
        yield TranscriptionFrame(text, self._user_id, time_now_iso8601(), finalized=True)
