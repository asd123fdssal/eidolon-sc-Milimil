from pipecat.frames.frames import (
    InputAudioRawFrame,
    ProposedUserStartedSpeakingFrame,
    ProposedUserStoppedSpeakingFrame,
    TranscriptionFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.tests.utils import SleepFrame, run_test

from eidolon import local_stt


async def test_local_stt_signals_barge_in_and_transcribes_a_completed_segment(monkeypatch):
    model = object()
    pcm = b"\x01\x00" * 1600

    def load(name):
        assert name == "base"
        return model

    def transcribe(loaded, audio):
        assert loaded is model
        assert audio.startswith(pcm)
        return "안녕하세요"

    monkeypatch.setattr(local_stt, "load_model", load)
    monkeypatch.setattr(local_stt, "_transcribe", transcribe)
    down, _ = await run_test(
        local_stt.LocalWhisperSTT("base"),
        frames_to_send=[
            VADUserStartedSpeakingFrame(),
            InputAudioRawFrame(pcm, 16000, 1),
            SleepFrame(0.05),
            VADUserStoppedSpeakingFrame(),
            SleepFrame(0.05),
        ],
    )

    started, stopped, transcript = [
        frame for frame in down
        if isinstance(frame, (
            ProposedUserStartedSpeakingFrame, ProposedUserStoppedSpeakingFrame, TranscriptionFrame
        ))
    ]
    assert isinstance(started, ProposedUserStartedSpeakingFrame)
    assert isinstance(stopped, ProposedUserStoppedSpeakingFrame)
    assert isinstance(transcript, TranscriptionFrame)
    assert transcript.finalized and transcript.text == "안녕하세요"
