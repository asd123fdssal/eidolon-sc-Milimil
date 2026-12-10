"""The backend's HTTP API."""

import asyncio
import json
import math
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import aclosing, asynccontextmanager
from dataclasses import asdict, replace
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.types import Receive, Scope, Send
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from eidolon.admission import CoolingDown
from eidolon.assembly import Backend
from eidolon.call import (
    CallFailed,
    CallsBusy,
    CallNotFound,
    CallOptions,
    IceCandidate,
    Quality,
    SessionDescription,
    StillPlacing,
)
from eidolon.characters import Character, ScriptedLine, in_idol_order, signature_url
from eidolon.config import FishAudioModel
from eidolon.database import readable
from eidolon.engine import ENDED, TurnJudged, shown
from eidolon.greetings import (
    LANDING_MEMORY_STILL_PATH,
    call_opener_path,
    call_poster_path,
    greeting_path,
    voxels_path,
)
from eidolon.read_aloud import NoVoice, ReadAloudFailed
from eidolon.reply_format import Segment, SegmentComplete, SegmentDelta, SpeechDelta
from eidolon.own_keys import (
    BroughtKeys,
    CallsUnavailable,
    NoSpeechSynthesis,
    OwnKeyFailed,
    UnknownService,
    named_services,
)
from eidolon.producer import (
    MAX_CITY_PART_LENGTH,
    MAX_FORM_OF_ADDRESS_LENGTH,
    Birthday,
    City,
    Gender,
    ProducerProfile,
    is_day_of_the_year,
    is_timezone,
)
from eidolon.account_api import OwnKeysInput, add_account_routes
from eidolon.cities_api import add_city_routes
from eidolon.admin_api import add_admin_routes
from eidolon.admin_backup_api import add_admin_backup_routes
from eidolon.dashboard import add_dashboard_routes
from eidolon.data_package_api import add_data_package_routes
from eidolon.admin_users_api import add_admin_user_routes
from eidolon.admin_config_api import add_admin_config_routes
from eidolon.admin_prices_api import add_admin_price_routes
from eidolon.announcements_api import add_announcement_routes
from eidolon.bar_api import add_bar_routes
from eidolon.calendar_api import add_calendar_routes
from eidolon.cycles_api import add_cycle_routes
from eidolon.letters_api import add_letter_routes
from eidolon.moments_api import add_moment_routes
from eidolon.push import Push
from eidolon.gifts_api import add_gift_routes
from eidolon.groups_api import add_group_routes
from eidolon.invites_api import add_invite_routes
from eidolon.photos_api import add_photo_routes
from eidolon.schedule_api import add_schedule_routes
from eidolon.sessions import DeviceTimezone, UserId, session_middleware
from eidolon.sponsor_api import add_sponsor_routes
from eidolon.stats import add_stats_routes
from eidolon.service_status import add_service_status_routes
from eidolon.stand_outfits import list_path, outfit_path
from eidolon.store import Conversation, ConversationEvent, IsCurrent, Message, ReachOut, Recorded
from eidolon.throttle import Throttled
from eidolon.turn_outcome import TurnOutcome
from eidolon.usage import OverLimit
from eidolon.world import World

HEALTH_TIMEOUT = 5.0
"""How long, in seconds, the health check may take before the backend is taken not to
serve: its threads may all be taken."""

_PICTURE_CACHE = {"Cache-Control": "public, max-age=86400"}
"""Avatars and call backgrounds change only with a deploy (ADR-0003): browsers keep them a
day, then revalidate by ETag, so lists showing every avatar don't download them each visit."""


_PICTURE_TYPES = {".webp": "image/webp"}
"""Types FileResponse cannot guess: Python 3.11 knows no .webp (signatures), nor does a slim
image without /etc/mime.types. Others it guesses from the suffix."""


def _picture(path: Path, request: Request) -> Response:
    """An avatar, call background or signature, or a 304 when the browser's copy is still
    current; FileResponse sets the ETag but, unlike StaticFiles, never answers 304 itself."""
    response = FileResponse(
        path,
        headers=_PICTURE_CACHE,
        media_type=_PICTURE_TYPES.get(path.suffix.lower()),
        stat_result=path.stat(),
    )
    etag = response.headers["etag"]
    cached_etags = request.headers.get("if-none-match", "")
    if etag in (tag.strip() for tag in cached_etags.split(",")):
        return Response(status_code=304, headers={"ETag": etag, **_PICTURE_CACHE})
    return response


class MemoryAudienceInput(BaseModel):
    visible_to: str | None


class NewConversation(BaseModel):
    character_id: str


class TurnInput(BaseModel):
    text: str
    own_keys: OwnKeysInput | None = None
    """The user's own keys, which their browser keeps, for the turn to run on; the shape
    calls bring too. A turn uses only the LLMs and image generation, voice keys brought
    along go unused."""
    own_llm: object = None
    """Where pages from before brought their own LLM. Transitional, to be deleted once no
    such page is left open: a turn bringing it is refused, asking for a refresh, rather
    than quietly run on the deployer's key and counted."""
    read_aloud_model: FishAudioModel | None = None
    """The model of the user's own key for speech synthesis, where their browser keeps one,
    but not the key: her reply is written with delivery cues as the model it would be read
    aloud with reads them (GLOSSARY.md「朗读」), the deployer's without it."""


class ReadAloudInput(BaseModel):
    own_keys: OwnKeysInput | None = None
    """The user's own keys, which their browser keeps: her words are read aloud on theirs
    for speech synthesis, if it brings it; the others go unused."""


class CallRequest(BaseModel):
    conversation_id: str
    muted: bool = False
    quality: Quality = "standard"
    own_keys: OwnKeysInput | None = None
    """The user's own keys, which their browser keeps, for the call to run on."""


class BirthdayInput(BaseModel):
    month: int
    day: int

    @model_validator(mode="after")
    def _day_of_the_year(self) -> "BirthdayInput":
        if not is_day_of_the_year(self.month, self.day):
            raise ValueError(f"{self.month}월 {self.day}일은 달력에 없는 날짜예요.")
        return self


class CityInput(BaseModel):
    """The producer's city, as `/api/cities` found it."""

    name: str = Field(min_length=1, max_length=MAX_CITY_PART_LENGTH)
    adm2: str = Field("", max_length=MAX_CITY_PART_LENGTH)
    adm1: str = Field("", max_length=MAX_CITY_PART_LENGTH)
    country: str = Field("", max_length=MAX_CITY_PART_LENGTH)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class ProfileInput(BaseModel):
    """The whole producer profile; a field left out or empty returns to its default."""

    form_of_address: str | None = None
    gender: Gender | None = None
    timezone: str | None = None
    birthday: BirthdayInput | None = None
    city: CityInput | None = None

    @field_validator("form_of_address")
    @classmethod
    def _address(cls, value: str | None) -> str | None:
        value = (value or "").strip()
        if len(value) > MAX_FORM_OF_ADDRESS_LENGTH:
            raise ValueError(f"호칭은 {MAX_FORM_OF_ADDRESS_LENGTH}자까지 입력할 수 있어요.")
        return value or None

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, value: str | None) -> str | None:
        value = (value or "").strip()
        if value and not is_timezone(value):
            raise ValueError(f"알 수 없는 시간대예요: {value}")
        return value or None


class Offer(BaseModel):
    """A WebRTC offer as the Pipecat client sends it; `requestData` carries our CallRequest."""

    model_config = ConfigDict(populate_by_name=True)

    sdp: str
    type: str
    pc_id: str | None = None
    restart_pc: bool | None = None
    call: CallRequest | None = Field(None, alias="requestData")


class IceCandidateInput(BaseModel):
    candidate: str
    sdp_mid: str
    sdp_mline_index: int


class IceCandidates(BaseModel):
    """ICE candidates the browser trickles in for one of its calls."""

    pc_id: str
    candidates: list[IceCandidateInput]


def _stand(character: Character, assets_url: str | None) -> dict | None:
    """Her stand on the call screen: where her default outfit's files are, and her outfit
    list (`stand_outfits`). None, and her call background alone, unless her idol, her
    default outfit and the stand assets are all configured."""
    if character.idol_id is None or character.default_outfit is None or assets_url is None:
        return None
    outfit = character.default_outfit
    return {
        "default_outfit": {"id": outfit, "url": f"{assets_url}/{outfit_path(outfit)}"},
        "outfits_url": f"{assets_url}/{list_path(character.idol_id)}",
    }


def _greeting(character: Character, assets_url: str | None) -> dict | None:
    """Her greeting on the landing page: what she says as people see it, its subtitle, and
    where `eidolon greeting upload` puts its audio (`greeting_path`), without asking the
    bucket whether it is there; no audio unless the stand assets and her voice are
    configured. None without a greeting."""
    return _scripted(character.greeting, greeting_path(character), assets_url)


def _call_opener(character: Character, assets_url: str | None) -> dict | None:
    """Her call opener on the landing page, as her greeting is (`call_opener_path`); None
    without one."""
    return _scripted(character.call_opener, call_opener_path(character), assets_url)


def _call_poster(character: Character, assets_url: str | None) -> str | None:
    """Her card on the landing page's incoming call (ADR-0003, 2026-10-12), at
    `call_poster_path`, listed without asking the bucket whether it is there (the page shows
    her colour instead when it is not). None unless the stand assets are served."""
    return f"{assets_url}/{call_poster_path(character)}" if assets_url else None


def _voxels(character: Character, assets_url: str | None) -> str | None:
    """Her voxel figure in the landing page's act about memory (ADR-0003, 2026-10-16), at
    `voxels_path`, listed as her call poster is."""
    return f"{assets_url}/{voxels_path(character)}" if assets_url else None


def _scripted(line: ScriptedLine | None, path: str | None, assets_url: str | None) -> dict | None:
    if line is None:
        return None
    return {
        "ja": line.ja,
        "subtitle": line.subtitle,
        "audio_url": f"{assets_url}/{path}" if assets_url and path else None,
    }


def _unit(character: Character, world: World | None) -> dict:
    """Her unit, its reading in hiragana, and where it is in the units' official order
    (`World.unit_of`); all None without the world setting, or if its sources could not
    agree on her unit."""
    unit, order = (world.unit_of(character.name) if world else None) or (None, None)
    reading = world.units[order].reading if world and order is not None else None
    return {"unit": unit, "unit_reading": reading, "unit_order": order}


def create_app(backend: Backend) -> FastAPI:
    """The API over `backend`, which the app closes when it shuts down."""
    store, characters, engine = backend.store, backend.characters, backend.engine
    memory, calls, admissions = backend.memories, backend.calls, backend.admissions
    gift_catalog, titles = backend.gift_catalog, backend.titles

    def gift_of(event: ConversationEvent) -> dict:
        """For a gift record, which gift and its name, to show it by."""
        if event.gift_id is None:
            return {}
        return {"gift_id": event.gift_id, "gift_name": gift_catalog[event.gift_id].name}

    def last_shown(last: Recorded | None) -> dict | None:
        """The last thing in a conversation as a list shows it: a message without its
        delivery cues, marked `photo` if it is her reply with a photo she sent (not one being
        generated or not sent after all), or a conversation event, with which gift for a gift
        and since when for her being unwell, or her reach-out, shown as her message is, marked
        `reach_out`; None while it has none."""
        if last is None:
            return None
        if isinstance(last, ConversationEvent):
            since = (
                {"first_day": last.first_day, "days_ago": last.days_ago}
                if last.kind == "unwell" else {}
            )
            return {"type": "event", "kind": last.kind, "created_at": last.created_at} | gift_of(
                last
            ) | since
        if isinstance(last, ReachOut):
            said = last.without_cues()
            return {
                "role": "character",
                "text": None,
                "ja": said.ja,
                "zh": said.zh,
                "created_at": said.created_at,
                "reach_out": True,
            }
        shown = last.without_cues()
        return {
            "role": shown.role,
            "text": shown.text,
            "ja": shown.ja,
            "zh": shown.zh,
            "created_at": shown.created_at,
        } | ({"photo": True} if shown.photo_sent else {})

    def recorded(entry: Recorded) -> dict:
        """A message, conversation event or reach-out as the browser reads it."""
        if isinstance(entry, ConversationEvent):
            return entry.shown() | gift_of(entry)
        return entry.shown()

    push = Push(backend.database, backend.settings.contact, lambda: backend.config.moments.enabled,
                characters=characters)
    background_turns: set[asyncio.Task[None]] = set()
    replying: dict[str, int] = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await backend.start()
        sender = asyncio.create_task(push.run())
        try:
            yield
        finally:
            tasks = [sender, *background_turns]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await backend.aclose()

    app = FastAPI(title="Eidolon-SC", lifespan=lifespan)
    app.state.backend = backend
    app.middleware("http")(session_middleware(backend.settings))

    @app.exception_handler(OverLimit)
    async def over_limit(_: Request, e: OverLimit) -> JSONResponse:
        """Refused for now, with when the user can go on (also as `Retry-After`); or, set
        to their own keys only, with no time to wait for."""
        if e.retry_at is None:
            return JSONResponse({"detail": str(e), "retry_at": None}, status_code=429)
        wait = max(1, math.ceil((e.retry_at - e.now).total_seconds()))
        return JSONResponse(
            {"detail": str(e), "retry_at": e.retry_at.isoformat()},
            status_code=429,
            headers={"Retry-After": str(wait)},
        )

    @app.exception_handler(CoolingDown)
    async def cooling_down(_: Request, e: CoolingDown) -> JSONResponse:
        """Refused while she is in a cooldown, with when it ends; told apart from the limit's
        429."""
        return JSONResponse(
            {"detail": str(e), "cooldown_until": e.cooldown_until.isoformat()}, status_code=409
        )

    @app.exception_handler(CallsUnavailable)
    async def calls_unavailable(_: Request, e: CallsUnavailable) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, status_code=503)

    @app.exception_handler(Throttled)
    async def throttled(_: Request, e: Throttled) -> JSONResponse:
        """Asked services on the internet too often: when to ask again, in words too."""
        wait = e.retry_after
        later = f"{wait}초" if wait < 120 else f"{math.ceil(wait / 60)}분"
        return JSONResponse(
            {"detail": f"{e} {later} 후에 다시 시도해 주세요."}, status_code=429,
            headers={"Retry-After": str(wait)},
        )

    @app.exception_handler(UnknownService)
    async def unknown_service(_: Request, e: UnknownService) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, status_code=422)

    @app.exception_handler(NoSpeechSynthesis)
    async def no_speech_synthesis(_: Request, e: NoSpeechSynthesis) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, status_code=503)

    @app.exception_handler(CallNotFound)
    async def call_not_found(_: Request, e: CallNotFound) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, status_code=404)

    @app.exception_handler(CallsBusy)
    async def calls_busy(_: Request, e: CallsBusy) -> JSONResponse:
        """Refused for now, as many calls being under way as there may be at once; told
        apart from calls being unavailable by its `code`."""
        return JSONResponse({"detail": str(e), "code": "calls_busy"}, status_code=503)

    @app.exception_handler(StillPlacing)
    async def still_placing(_: Request, e: StillPlacing) -> JSONResponse:
        """Refused for now, the user's last call not yet answered; as a conflict, told apart
        from a call refused for the limit's 429."""
        return JSONResponse({"detail": str(e)}, status_code=409)

    @app.exception_handler(CallFailed)
    async def call_failed(_: Request, e: CallFailed) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, status_code=500)

    @app.get("/api/promises")
    async def list_promises(user_id: UserId) -> list[dict]:
        return await backend.promises.list(user_id)

    @app.delete("/api/promises/{promise_id}", status_code=204)
    async def cancel_promise(promise_id: int, user_id: UserId) -> None:
        if not await backend.promises.cancel(user_id, promise_id):
            raise HTTPException(404, "취소할 약속을 찾을 수 없어요.")

    async def conversation_or_404(conversation_id: str, user_id: str) -> Conversation:
        conversation = await store.get_conversation(conversation_id)
        if conversation is None or conversation.user_id != user_id:
            raise HTTPException(404, "대화를 찾을 수 없어요.")
        if conversation.character_id not in characters:  # removed from the configuration
            raise HTTPException(404, "캐릭터를 찾을 수 없어요.")
        return conversation

    async def refuse_if_ended(conversation: Conversation) -> None:
        """A call into a conversation she has ended (GLOSSARY.md「已结束的对话」) is refused,
        before anything is asked or spent; told apart from the limit's 429."""
        if await store.ended(conversation.id) is not None:
            raise HTTPException(409, ENDED)

    async def conversation_to_call(conversation_id: str, user_id: str) -> Conversation:
        """The user's conversation a call is to go into, as `conversation_or_404` finds it,
        unless she has ended it (`refuse_if_ended`)."""
        conversation = await conversation_or_404(conversation_id, user_id)
        await refuse_if_ended(conversation)
        return conversation

    @app.get("/api/health")
    async def health() -> JSONResponse:
        """Whether the backend can serve: 503 when it cannot read the database in time,
        on a thread, as those it serves are."""
        try:
            ok = await asyncio.wait_for(
                asyncio.to_thread(readable, backend.settings.database_path), HEALTH_TIMEOUT
            )
        except TimeoutError:
            ok = False
        return JSONResponse({"ok": ok}, status_code=200 if ok else 503)

    add_account_routes(app, backend)
    add_admin_routes(app, backend)
    add_dashboard_routes(app, backend)
    add_admin_backup_routes(app, backend)
    add_admin_user_routes(app, backend)
    add_invite_routes(app, backend)
    add_admin_config_routes(app, backend)
    add_admin_price_routes(app, backend)
    add_announcement_routes(app, backend)
    add_gift_routes(app, backend)
    add_calendar_routes(app)
    add_schedule_routes(app, backend)
    add_cycle_routes(app, backend)
    add_moment_routes(app, backend)
    push.routes(app)
    add_letter_routes(app, backend)
    add_city_routes(app, backend)
    add_bar_routes(app, backend)
    add_group_routes(app, backend)
    add_photo_routes(app, backend)
    add_sponsor_routes(app, backend)
    add_data_package_routes(app, backend)
    add_stats_routes(app, backend)
    add_service_status_routes(app, backend.service_status)

    @app.get("/api/ice-servers")
    async def ice_servers(
        user_id: UserId, own: str = "", conversation: str | None = None
    ) -> dict:
        """What the browser needs before calling, if the call is to bring the user's own
        keys for the services `own` names (as `llm,tts,stt`), but none of the keys; also
        tells it when calls are unavailable, or, for a call into `conversation`, when she
        is in a cooldown or has ended it."""
        character_id = None
        if conversation:
            into = await conversation_to_call(conversation, user_id)
            character_id = into.character_id
        return await calls.ice_servers(user_id, named_services(own), character_id)

    tunnel_origin = os.getenv("EIDOLON_TUNNEL_ORIGIN")

    @app.post("/api/offer")
    async def offer(
        body: Offer, request: Request, user_id: UserId, device_timezone: DeviceTimezone = None
    ) -> dict:
        """WebRTC signalling: a new call into one of the user's conversations, on the user's
        own keys it brings, or a renegotiation, which brings none."""
        description = SessionDescription(body.sdp, body.type)
        if body.pc_id is not None:  # renegotiating, possibly on a fresh peer connection
            return await calls.renegotiate(
                user_id, body.pc_id, description, bool(body.restart_pc)
            )
        if body.call is None:
            raise HTTPException(422, "통화할 대화를 선택해 주세요.")
        conversation = await conversation_to_call(body.call.conversation_id, user_id)
        brought = body.call.own_keys.brought() if body.call.own_keys else BroughtKeys()
        if (
            backend.settings.domain is None
            and backend.settings.local_stt_model
            and tunnel_origin
            and request.headers.get("origin") == tunnel_origin
        ):
            brought = replace(brought, stt=None, prefer_local_stt=True)
        return await calls.start(
            user_id,
            conversation,
            characters[conversation.character_id],
            CallOptions(body.call.muted, body.call.quality, device_timezone),
            description,
            brought,
        )

    @app.patch("/api/offer")
    async def ice_candidates(body: IceCandidates, user_id: UserId) -> dict:
        candidates = [
            IceCandidate(c.candidate, c.sdp_mid, c.sdp_mline_index) for c in body.candidates
        ]
        await calls.add_candidates(user_id, body.pc_id, candidates)
        return {"ok": True}

    def shown_profile(profile: ProducerProfile) -> dict:
        """The profile, and whether the deployer can find cities (`finds_cities`, with a
        QWeather account): without, the city is not shown, nor is it any use."""
        return asdict(profile) | {"finds_cities": backend.config.qweather.on}

    @app.get("/api/profile")
    async def get_profile(user_id: UserId) -> dict:
        return shown_profile(await store.get_profile(user_id))

    @app.put("/api/profile")
    async def update_profile(body: ProfileInput, user_id: UserId) -> dict:
        birthday = body.birthday and Birthday(body.birthday.month, body.birthday.day)
        city = body.city and City(**body.city.model_dump())
        profile = ProducerProfile(
            body.form_of_address, body.gender, body.timezone, birthday, city
        )
        await store.save_profile(user_id, profile)
        return shown_profile(profile)

    local_audio_root = backend.settings.database_path.parent / "scripted-audio"
    local_audio_paths = {
        path for character in characters.values()
        for path in (greeting_path(character), call_opener_path(character))
        if path is not None
    }

    def scripted_audio_base(path: str | None) -> str | None:
        if path and (local_audio_root / path).is_file():
            return "/api/scripted-audio"
        return backend.settings.stand_assets_url

    @app.get("/api/scripted-audio/{kind}/{filename}")
    def scripted_audio(kind: str, filename: str) -> Response:
        path = f"{kind}/{filename}"
        file = local_audio_root / path
        if path not in local_audio_paths or not file.is_file():
            raise HTTPException(404)
        return FileResponse(file, media_type="audio/mpeg")

    @app.get("/api/characters")
    def list_characters() -> list[dict]:
        """Who there is to talk to; shown before signing in too, and on the landing page.
        In the order of their idol numbers, those without one after them as configured."""
        listed = in_idol_order(characters.values())
        return [
            {
                "id": c.id,
                "name": c.name,
                "intro": c.intro,
                "avatar_url": f"/api/characters/{c.id}/avatar" if c.avatar else None,
                "scsp_avatar_url": f"/api/characters/{c.id}/scsp-avatar" if c.scsp_avatar else None,
                "color": c.color,
                "birthday": f"{c.birthday.month:02}-{c.birthday.day:02}",
                "background_url": f"/api/characters/{c.id}/background" if c.background else None,
                "signature_url": signature_url(c),
                "stand": _stand(c, backend.settings.stand_assets_url),
                "idol_id": c.idol_id,
                "short_name": c.short_name,
                "name_zh": c.name_zh,
                "name_ko": c.name_ko,
                "name_kana": c.name_kana,
                "name_romaji": c.name_romaji,
                **_unit(c, backend.world),
                "greeting": _greeting(c, scripted_audio_base(greeting_path(c))),
                "call_opener": _call_opener(c, scripted_audio_base(call_opener_path(c))),
                "call_poster_url": _call_poster(c, backend.settings.stand_assets_url),
                "voxels_url": _voxels(c, backend.settings.stand_assets_url),
            }
            for c in listed
        ]

    @app.get("/api/landing")
    def landing() -> dict:
        """What the landing page shows that belongs to no one character: its act about memory
        as one picture, for visitors who see no animation (ADR-0003, 2026-10-16). Listed as a
        call poster is, without asking the bucket whether it is there (the page shows only the
        words instead); None unless the stand assets are served."""
        assets_url = backend.settings.stand_assets_url
        return {"memory_still_url": f"{assets_url}/{LANDING_MEMORY_STILL_PATH}" if assets_url else None}

    @app.get("/api/characters/{character_id}/avatar")
    def character_avatar(character_id: str, request: Request) -> Response:
        character = characters.get(character_id)
        if character is None or character.avatar is None:
            raise HTTPException(404, "이 캐릭터의 프로필 이미지를 찾을 수 없어요.")
        return _picture(character.avatar, request)

    @app.get("/api/characters/{character_id}/scsp-avatar")
    def character_scsp_avatar(character_id: str, request: Request) -> Response:
        """Her avatar in SCSP's set, for users who switched to it in settings."""
        character = characters.get(character_id)
        if character is None or character.scsp_avatar is None:
            raise HTTPException(404, "이 캐릭터의 SCSP 프로필 이미지를 찾을 수 없어요.")
        return _picture(character.scsp_avatar, request)

    @app.get("/api/characters/{character_id}/background")
    def character_background(character_id: str, request: Request) -> Response:
        """The picture behind her call screen, served like her avatar."""
        character = characters.get(character_id)
        if character is None or character.background is None:
            raise HTTPException(404, "이 캐릭터의 통화 배경 이미지를 찾을 수 없어요.")
        return _picture(character.background, request)

    @app.get("/api/characters/{character_id}/signature")
    def character_signature(character_id: str, request: Request) -> Response:
        """Her handwritten signature, at the end of her letters, served like her avatar."""
        character = characters.get(character_id)
        if character is None or character.signature is None:
            raise HTTPException(404, "이 캐릭터의 사인 이미지를 찾을 수 없어요.")
        return _picture(character.signature, request)

    @app.get("/api/characters/{character_id}/affinity")
    async def affinity(character_id: str, user_id: UserId) -> dict | None:
        """Her affinity with the user now, by tier only, and when the cooldown ends if she
        is in one; null while affinity is off."""
        if character_id not in characters:
            raise HTTPException(404, "캐릭터를 찾을 수 없어요.")
        status = await backend.affinities.status(user_id, character_id)
        return status and status.shown()

    @app.get("/api/memories")
    async def list_memories(user_id: UserId) -> list[dict]:
        """Newest first, each with the name of the character it was told to and whether
        it has been superseded (ADR-0014)."""
        return [
            {
                "id": m.id,
                "text": m.text,
                "source_character_id": m.source_character_id,
                "source_character_name": (
                    source.name_ko if (source := characters.get(m.source_character_id)) else None
                ) or m.source_character_name,
                "created_at": m.created_at,
                "superseded": m.superseded_by is not None,
                "visible_to": m.audience,
            }
            for m in await memory.entries(user_id)
        ]

    @app.patch("/api/memories/{memory_id}", status_code=204)
    async def set_memory_audience(memory_id: int, body: MemoryAudienceInput, user_id: UserId) -> None:
        if body.visible_to is not None and body.visible_to not in characters:
            raise HTTPException(422, "아이돌을 찾을 수 없어요.")
        if not await memory.set_audience(user_id, memory_id, body.visible_to):
            raise HTTPException(404, "기억을 찾을 수 없어요.")

    @app.delete("/api/memories/{memory_id}", status_code=204)
    async def delete_memory(memory_id: int, user_id: UserId) -> None:
        if not await memory.delete(user_id, memory_id):
            raise HTTPException(404, "기억을 찾을 수 없어요.")

    @app.delete("/api/memories", status_code=204)
    async def clear_memories(user_id: UserId) -> None:
        await memory.clear(user_id)

    @app.post("/api/conversations", status_code=201)
    async def create_conversation(body: NewConversation, user_id: UserId) -> dict:
        if body.character_id not in characters:
            raise HTTPException(404, "캐릭터를 찾을 수 없어요.")
        return asdict(await store.create_conversation(user_id, body.character_id))

    @app.get("/api/conversations")
    async def list_conversations(character_id: str, user_id: UserId) -> list[dict]:
        """Her conversations with the user, newest first, the first her current one; each
        with its title, null if it has none, the last thing in it, as the conversation list
        shows it, and whether she has ended it. Those being named are waited for a while."""
        await titles.settle(user_id)
        listed = await store.list_conversations(user_id, character_id)
        return [
            asdict(c) | {"last_message": last_shown(last), "ended": ended}
            for c, last, ended in listed
        ]

    @app.get("/api/conversations/latest")
    async def latest_conversations(user_id: UserId) -> list[dict]:
        """For the conversation list: each character's newest conversation with the user, the
        last thing in it, a message, a conversation event or a reach-out (null while it has
        none), whether it has a reach-out the user has not seen, and whether she has a letter
        to the user they have not read, in one request."""
        unread = await backend.letters.unread_from(user_id)
        unread_replies = await push.unread_replies(user_id)
        return [
            {
                "character_id": c.character_id,
                "conversation_id": c.id,
                "created_at": c.created_at,
                "last_message": last_shown(last),
                "unseen_reach_out": unseen,
                "unread_letter": c.character_id in unread,
                "replying": c.id in replying,
                "unread_replies": unread_replies.get(c.id, 0),
            }
            for c, last, unseen in await store.latest_conversations(user_id)
        ]

    @app.delete("/api/conversations/{conversation_id}", status_code=204)
    async def delete_conversation(conversation_id: str, user_id: UserId) -> None:
        """Delete a past conversation (GLOSSARY.md「历史对话」), for good; her current one is
        not deleted (409)."""
        conversation = await conversation_or_404(conversation_id, user_id)
        try:
            await store.delete_conversation(conversation)
        except IsCurrent:
            raise HTTPException(409, "현재 대화는 삭제할 수 없어요.") from None

    @app.get("/api/conversations/{conversation_id}/messages")
    async def list_messages(conversation_id: str, user_id: UserId) -> list[dict]:
        """The conversation's record: its messages, conversation events and reach-outs, in
        order. The user reads it: its reach-outs are seen from now on."""
        conversation = await conversation_or_404(conversation_id, user_id)
        entries = await store.read_by_user(conversation.id)
        through = max((entry.id for entry in entries if isinstance(entry, Message)), default=0)
        if through:
            await push.read_replies(user_id, conversation.id, through)
        return [recorded(entry) for entry in entries]

    @app.put("/api/conversations/{conversation_id}/read/{message_id}", status_code=204)
    async def read_reply(conversation_id: str, message_id: int, user_id: UserId) -> None:
        await conversation_or_404(conversation_id, user_id)
        await push.read_replies(user_id, conversation_id, message_id)

    @app.post("/api/conversations/{conversation_id}/turns")
    async def text_turn(
        conversation_id: str,
        body: TurnInput,
        user_id: UserId,
        device_timezone: DeviceTimezone = None,
    ) -> StreamingResponse:
        conversation = await conversation_or_404(conversation_id, user_id)
        if body.own_llm is not None:  # transitional: see `TurnInput.own_llm`
            raise HTTPException(422, "페이지가 업데이트됐어요. 새로고침한 뒤 다시 보내 주세요.")
        brought = body.own_keys.brought() if body.own_keys else BroughtKeys()
        finish_in_background = await push.enabled(user_id)
        # Cancelled meanwhile, what is let in never runs, so is settled as left.
        admission = await admissions.admitted(
            admissions.turn(user_id, conversation.character_id, brought),
            lambda let_in: TurnOutcome(let_in.recording, let_in.settle).over(
                cut_short_by_failure=False
            ),
        )
        outcome = TurnOutcome(admission.recording, admission.settle)
        replying[conversation_id] = replying.get(conversation_id, 0) + 1

        async def finish() -> None:
            try:
                await outcome.over(cut_short_by_failure=False)
            finally:
                remaining = replying[conversation_id] - 1
                if remaining:
                    replying[conversation_id] = remaining
                else:
                    del replying[conversation_id]

        async def events() -> AsyncIterator[str]:
            # Closed as the response is, so that the turn is no longer under way once the user
            # has gone (`Store.taking_turn`).
            async with outcome.running():
                async with aclosing(engine.turn(
                    conversation, body.text, admission.llms, device_timezone,
                    voiced_by=backend.own_keys.read_aloud_model(body.read_aloud_model),
                    own_image=brought.image,
                )) as turn:
                    async for event in turn:
                        outcome.see(event)
                        if isinstance(event, SegmentDelta):
                            outcome.began_speaking()  # the reply's first words have appeared
                        if isinstance(event, SegmentComplete | SpeechDelta | TurnJudged):
                            continue
                        yield _sse(shown(event))

        if not finish_in_background:
            return _TurnResponse(events(), finish)

        queue: asyncio.Queue[str | None] = asyncio.Queue()
        connected = True

        async def produce() -> None:
            try:
                async with aclosing(events()) as stream:
                    async for event in stream:
                        if connected:
                            queue.put_nowait(event)
            finally:
                try:
                    await finish()
                finally:
                    if connected:
                        queue.put_nowait(None)

        async def read() -> AsyncIterator[str]:
            while (event := await queue.get()) is not None:
                yield event
            await task

        async def disconnect() -> None:
            nonlocal connected
            connected = False
            while not queue.empty():
                queue.get_nowait()

        task = asyncio.create_task(produce())
        background_turns.add(task)

        def finished(completed: asyncio.Task[None]) -> None:
            background_turns.discard(completed)
            if not completed.cancelled() and (error := completed.exception()) is not None:
                asyncio.get_running_loop().call_exception_handler({
                    "message": "Background chat turn failed", "exception": error,
                })

        task.add_done_callback(finished)
        return _TurnResponse(read(), disconnect)

    async def read_aloud(
        conversation: Conversation, segments: list[Segment] | None, body: ReadAloudInput,
        user_id: str,
    ) -> Response:
        """Her `segments` read aloud (GLOSSARY.md「朗读」), as mp3 for the user's browser alone:
        404 without them; 503 with no key for speech synthesis, or her voice not configured;
        429 with no read-alouds left this hour; 502 if Fish Audio failed, with `code` "own_key" if on the user's own key,
        saying why."""
        if segments is None:
            raise HTTPException(404, "메시지를 찾을 수 없어요.")
        brought = body.own_keys.brought() if body.own_keys else BroughtKeys()
        character = characters[conversation.character_id]
        try:
            audio = await backend.read_aloud.voice(
                user_id, character.voice_id, segments, brought,
                voicevox_speaker=character.voicevox_speaker,
            )
        except OwnKeyFailed as e:
            return JSONResponse({"detail": e.message, "code": "own_key"}, status_code=502)
        except ReadAloudFailed as e:
            return JSONResponse({"detail": str(e)}, status_code=502)
        except NoVoice as e:
            return JSONResponse({"detail": str(e)}, status_code=503)
        return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})

    @app.post("/api/conversations/{conversation_id}/messages/{message_id}/read-aloud")
    async def read_reply_aloud(
        conversation_id: str, message_id: int, body: ReadAloudInput, user_id: UserId
    ) -> Response:
        """Her reply read aloud, in any of the user's conversations with her, past and ended
        ones too, cooling down or not: it is no turn."""
        conversation = await conversation_or_404(conversation_id, user_id)
        segments = await store.reply_said(conversation.id, message_id)
        return await read_aloud(conversation, segments, body, user_id)

    @app.post("/api/conversations/{conversation_id}/reach-outs/{reach_out_id}/read-aloud")
    async def read_reach_out_aloud(
        conversation_id: str, reach_out_id: int, body: ReadAloudInput, user_id: UserId
    ) -> Response:
        """Her reach-out read aloud, as her replies are."""
        conversation = await conversation_or_404(conversation_id, user_id)
        segments = await store.reach_out_said(conversation.id, reach_out_id)
        return await read_aloud(conversation, segments, body, user_id)

    return app


class _TurnResponse(StreamingResponse):
    """A text turn's events, `end` called once they are sent or the page is gone, even
    gone before they began, when the stream of them never runs."""

    def __init__(self, events: AsyncIterator[str], end: Callable[[], Awaitable[None]]) -> None:
        super().__init__(
            events,
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
        self._end = end

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self._end()


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
