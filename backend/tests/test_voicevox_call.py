import io
import json
import wave

import httpx
from pipecat.frames.frames import (
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    OutputTransportMessageFrame,
    TTSAudioRawFrame,
    TTSStartedFrame,
    TTSStoppedFrame,
)
from pipecat.tests.utils import run_test

from eidolon import call
from eidolon.voicevox import synthesize_wav


async def test_voicevox_call_produces_mono_pcm_and_announces_the_segment(monkeypatch):
    pcm = b"\x01\x00" * 160
    wav = io.BytesIO()
    with wave.open(wav, "wb") as output:
        output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        output.writeframes(pcm)

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.params["speaker"] == "7"
        if request.url.path == "/audio_query":
            assert request.url.params["text"] == "おはよう。"
            return httpx.Response(200, json={"outputStereo": True})
        assert request.url.path == "/synthesis"
        assert json.loads(request.content) == {"outputStereo": False, "outputSamplingRate": 16000}
        return httpx.Response(200, content=wav.getvalue())

    async def synthesize(url, speaker, text, *, sample_rate):
        return await synthesize_wav(
            url, speaker, text, sample_rate=sample_rate, transport=httpx.MockTransport(respond)
        )

    monkeypatch.setattr(call, "synthesize_wav", synthesize)
    tts = call.VoicevoxTTS("http://voicevox:50021", 7, 16000)
    frames, _ = await run_test(
        tts,
        frames_to_send=[
            LLMFullResponseStartFrame(),
            call.SegmentTextFrame("おは", 3, 2),
            call.SegmentTextFrame("よう。", 3, 2),
            call.SegmentCompleteFrame(3, 2),
            LLMFullResponseEndFrame(),
        ],
    )

    start, announcement, audio, stop = [
        frame for frame in frames
        if isinstance(frame, (TTSStartedFrame, OutputTransportMessageFrame, TTSAudioRawFrame, TTSStoppedFrame))
    ]
    assert isinstance(start, TTSStartedFrame)
    assert isinstance(announcement, OutputTransportMessageFrame)
    assert isinstance(audio, TTSAudioRawFrame)
    assert isinstance(stop, TTSStoppedFrame)
    assert (audio.audio, audio.sample_rate, audio.num_channels) == (pcm, 16000, 1)
    assert announcement.message["data"] == {"type": "segment-playing", "reply": 3, "segment": 2}
