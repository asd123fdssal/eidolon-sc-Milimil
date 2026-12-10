"""Request WAV audio from the local VOICEVOX engine."""

import httpx


async def synthesize_wav(
    url: str,
    speaker: int,
    text: str,
    *,
    sample_rate: int | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bytes:
    params = {"speaker": speaker}
    async with httpx.AsyncClient(
        base_url=url, trust_env=False, timeout=httpx.Timeout(60, connect=10), transport=transport
    ) as client:
        query = await client.post("audio_query", params={**params, "text": text})
        query.raise_for_status()
        audio_query = query.json()
        if not isinstance(audio_query, dict):
            raise ValueError("VOICEVOX returned an invalid audio query")
        if sample_rate is not None:
            audio_query.update(outputSamplingRate=sample_rate, outputStereo=False)
        response = await client.post("synthesis", params=params, json=audio_query)
        response.raise_for_status()
        wav = response.content
        if wav[:4] != b"RIFF" or wav[8:12] != b"WAVE":
            raise ValueError("VOICEVOX returned an invalid WAV")
        return wav
