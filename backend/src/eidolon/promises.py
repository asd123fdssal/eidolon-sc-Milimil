"""One-time commitments made in a direct text conversation."""

import logging
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Literal
from zoneinfo import ZoneInfo

from eidolon.judge import SAID, JudgeError

if TYPE_CHECKING:
    from collections.abc import Callable

    from eidolon.clock import Clock
    from eidolon.config import JudgeSettings
    from eidolon.data_access import Database
    from eidolon.judge import JudgeModel
    from eidolon.schedule import Schedules
    from eidolon.service_clients import Lease
    from eidolon.store import Conversation, Message, Store

Kind = Literal["office", "time", "cancel", "list"]
log = logging.getLogger(__name__)
_CONTACT = r"(?:먼저 )?(?:연락\s*해|알려|메시지 보내|말 걸어|톡\s*해)\s*(?:줘|주세요)"
_OFFICE = re.compile(r"(?:너(?:가|는)? )?(?:사무실|사무소|회사)(?:에)? (?:도착하면|도착했을 때|가면) " + _CONTACT)
_TIME = re.compile(r"(오늘|내일)?\s*(오전|오후|아침|밤|저녁)?\s*(\d{1,2})시\s*(?:(\d{1,2})분)?\s*에 " + _CONTACT)
_TIME_WINDOWS = {
    "아침": (9, 12), "오전": (10, 12), "점심": (12, 14),
    "오후": (15, 18), "저녁": (19, 22), "밤": (22, 24),
}
_WINDOW = re.compile(
    r"(?:(오늘|내일)\s*)?(" + "|".join(_TIME_WINDOWS) + r")(?:\s*(?:쯤|때))?에? " + _CONTACT
)
_LATER = re.compile(r"(?:이따(?:가)?|있다(?:가)?|나중에|조금 이따(?:가)?) " + _CONTACT)
_CANCEL = re.compile(r"(?:아까 )?(?:연락해\s*달라는 거|(?:마지막 )?약속(?:을)?) 취소해\s*(?:줘|주세요)")
_LIST = re.compile(r"(?:내 )?약속(?:을)? (?:확인해|보여)\s*(?:줘|주세요)")
_ARRIVAL = re.compile(r"도착|귀가|들어가|돌아가|着[いく]|帰[っる]|到[家了达]|回家")
_SPEAKER_ARRIVES = re.compile(
    r"(?<!\w)(?:제가|내가|저는|나는)\s+(?:(?:\w+\s+){0,2}\w+에\s+)?"
    r"(?:도착|귀가|들어가|돌아가)"
)
_ARRIVAL_QUESTION = {
    "type": "noul",
    "instructions": (
        f"Classify the user's dialogue in '{SAID}'. Start by identifying who would send "
        "the later message. If the user says they will send it (e.g. 연락할게요), answer "
        "false. If they ask the listener to send it, identify whose arrival triggers it. "
        "For 도착하면 연락해 주세요 with an unstated arrival subject, assume the listener "
        "will arrive and send the message. A separate remark about the user's travel "
        "plans does not change that. An explicit arrival subject overrides this default."
    ),
    "criteria": {
        "true": "The listener is asked to contact the user when the listener gets home or "
                "arrives at an unspecified destination. Example: 집에 들어가면 톡 남겨줄래요?",
        "false": "The user offers to contact the listener (제가 도착하면 연락할게요), "
                 "the trigger is the user's or a third party's arrival, the contact is "
                 "negated, or this is a farewell, quotation, hypothetical, explicit clock "
                 "time or a named non-home destination.",
    },
}
_OTHER_ARRIVAL_QUESTION = {
    "type": "noul",
    "instructions": (
        f"In '{SAID}', is someone other than the listener explicitly named as the person "
        "who will arrive in the arrival condition? Focus on the subject of the arrival "
        "verb. In Korean, 제가 or 내가 means the speaker and 친구가 means a friend. "
        "Ignore subjects in separate remarks about travel plans."
    ),
    "criteria": {
        "true": "제가 집에 도착하면 연락해 주세요. 친구가 도착하면 알려 줘.",
        "false": "집에 도착하면 연락해 주세요. 저는 버스를 탈게요. 도착하면 알려 줘.",
    },
}


@dataclass(frozen=True)
class Request:
    kind: Kind
    day: str | None = None
    period: str | None = None
    hour: int | None = None
    minute: int = 0


def parse_request(text: str) -> Request | None:
    text = " ".join(text.strip().rstrip(".!?。！？").split())
    if _OFFICE.fullmatch(text):
        return Request("office")
    if match := _TIME.fullmatch(text):
        day, period, hour, minute = match.groups()
        return Request("time", day, period, int(hour), int(minute or 0))
    if match := _WINDOW.fullmatch(text):
        day, period = match.groups()
        return Request("time", day, period)
    if _LATER.fullmatch(text):
        return Request("time")
    if _CANCEL.fullmatch(text):
        return Request("cancel")
    if _LIST.fullmatch(text):
        return Request("list")
    return None


def promised_time(request: Request, now: datetime, zone: ZoneInfo) -> datetime | None:
    local = now.astimezone(zone)
    hour = request.hour
    if hour is None:
        if request.period is None:
            return (now + timedelta(minutes=30)).replace(second=0, microsecond=0).astimezone(UTC)
        preferred, end = _TIME_WINDOWS[request.period]
        midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
        if request.day == "내일":
            midnight += timedelta(days=1)
        elif request.day is None and local >= midnight + timedelta(hours=end):
            midnight += timedelta(days=1)
        soon = local.replace(second=0, microsecond=0) + timedelta(minutes=15)
        due = max(midnight + timedelta(hours=preferred), soon)
        return due.astimezone(UTC) if due < midnight + timedelta(hours=end) else None
    if request.period:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if request.period in ("오후", "저녁", "밤") else 0)
    if not 0 <= hour < 24 or not 0 <= request.minute < 60:
        return None
    due = local.replace(hour=hour, minute=request.minute, second=0, microsecond=0)
    if request.day == "내일" or (request.day is None and due <= local):
        due += timedelta(days=1)
    due = due.astimezone(UTC)
    return due if due > now else None


def next_office_arrival(now: datetime, zone: ZoneInfo) -> datetime:
    local = now.astimezone(zone)
    arrival = local.replace(hour=9, minute=0, second=0, microsecond=0)
    if arrival <= local:
        arrival += timedelta(days=1)
    if arrival.weekday() >= 5:
        arrival += timedelta(days=7 - arrival.weekday())
    return arrival


OFFICE_LABEL = "사무실에 도착하면 먼저 연락하기"
TIME_LABEL = "약속한 시각에 먼저 연락하기"
_LABELS = {"office": OFFICE_LABEL, "time": TIME_LABEL}
_ARRIVALS = {
    "office": "나 방금 사무실에 도착했어. 도착하면 연락하기로 했잖아.",
    "time": "우리 연락하기로 한 시간이야. 지금 뭐 하고 있어?",
}


class Promises:
    def __init__(
        self, db: "Database", store: "Store", schedules: "Schedules", clock: "Clock",
        *, lease_judge: "Callable[[], Lease[JudgeModel, JudgeSettings] | None] | None" = None,
    ):
        self._db = db
        self._store = store
        self._schedules = schedules
        self._clock = clock
        self._lease_judge = lease_judge
        db.prepare(_open)

    async def _is_arrival_request(self, text: str) -> bool:
        if self._lease_judge is None or not _ARRIVAL.search(text) or _SPEAKER_ARRIVES.search(text):
            return False
        lease = self._lease_judge()
        if lease is None:
            return False
        try:
            answers = await lease.client.ask(
                {SAID: text}, {"arrival": _ARRIVAL_QUESTION, "other": _OTHER_ARRIVAL_QUESTION},
            )
            score = answers.get("arrival", {}).get("noul")
            other = answers.get("other", {}).get("noul")
            return (type(score) in (int, float) and 0.9 <= score <= 1
                    and type(other) in (int, float) and 0 <= other <= 0.1)
        except JudgeError:
            log.warning("Could not judge an arrival promise", exc_info=True)
            return False
        finally:
            lease.release()

    async def answer(
        self, conversation: "Conversation", text: str, device_timezone: str | None,
    ) -> "Message | None":
        from eidolon.producer import effective_timezone
        from eidolon.schedule import starts_at

        request = parse_request(text)
        if request is None and await self._is_arrival_request(text):
            request = Request("time")
        if request is None:
            return None
        if request.kind in ("cancel", "list"):
            return await self._db.write(_answer, conversation.id, text, request.kind, None)

        now = self._clock()
        profile = await self._store.get_profile(conversation.user_id)
        zone = ZoneInfo(effective_timezone(profile, device_timezone))
        if request.kind == "time":
            due = promised_time(request, now, zone)
        else:
            due = next_office_arrival(now, zone)
            schedule = await self._schedules.hers(
                conversation.user_id, conversation.character_id, device_timezone,
            )
            if schedule is not None:
                for job in schedule.jobs:
                    if job.job.category == "private" or not re.search(
                        r"사무소에서|사무실에서|在事务所", job.job.note,
                    ):
                        continue
                    start = starts_at(job.week, job.day, job.slot, zone)
                    if start > now:
                        due = start
                        break
        return await self._db.write(
            _answer, conversation.id, text, request.kind, due.astimezone(zone) if due else None,
        )

    async def list(self, user_id: str) -> list[dict]:
        return await self._db.read(_list, user_id)

    async def cancel(self, user_id: str, promise_id: int) -> bool:
        return await self._db.write(_cancel, user_id, promise_id)

    async def run_due(self, in_call: "Callable[[str], bool]") -> None:
        now = self._clock().astimezone(UTC).isoformat()
        for promise_id, conversation_id in await self._db.read(_due, now):
            if not in_call(conversation_id) and not self._store.is_taking_turn(conversation_id):
                await self._db.write(_deliver, promise_id, now)


def _open(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS promises (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id TEXT NOT NULL REFERENCES conversations(id),
            kind TEXT NOT NULL CHECK (kind IN ('office', 'time')),
            due_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'fulfilled', 'cancelled'))
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS promises_due ON promises(status, due_at)")
    db.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS promises_pending
        ON promises(conversation_id, kind, due_at) WHERE status = 'pending'
    """)


def _answer(db: sqlite3.Connection, conversation_id: str, text: str,
            kind: Kind, due: datetime | None) -> "Message":
    from eidolon.reply_format import Segment
    from eidolon.store import Typed, add_turn

    if kind == "cancel":
        cancelled = db.execute(
            "UPDATE promises SET status = 'cancelled' WHERE id = ("
            " SELECT MAX(id) FROM promises WHERE conversation_id = ? AND status = 'pending')",
            (conversation_id,),
        ).rowcount
        reply = "응, 가장 최근 약속을 취소했어." if cancelled else "취소할 약속이 없어."
    elif kind == "list":
        pending = db.execute(
            "SELECT kind FROM promises WHERE conversation_id = ? AND status = 'pending'"
            " ORDER BY due_at, id", (conversation_id,),
        )
        labels = ", ".join(_LABELS[row[0]] for row in pending)
        reply = f"기다리고 있는 약속은 이거야. {labels}. 시간은 약속 탭에서 볼 수 있어." if labels else (
            "이 대화에서 기다리고 있는 약속은 없어. 지난 약속은 약속 탭에서 볼 수 있어."
        )
    elif due is None:
        reply = "이미 지난 시간이거나 확인할 수 없는 시간이야. 다시 알려줘."
    else:
        db.execute(
            "INSERT INTO promises(conversation_id, kind, due_at) VALUES (?, ?, ?)"
            " ON CONFLICT DO NOTHING",
            (conversation_id, kind, due.astimezone(UTC).isoformat()),
        )
        reply = (
            f"응, {due.month}월 {due.day}일 {due.hour}시쯤 사무실에 도착하면 먼저 연락할게."
            if kind == "office"
            else f"응, {due.month}월 {due.day}일 {due:%H:%M}에 먼저 연락할게."
        )
    return add_turn(db, conversation_id, text, [Segment(zh=reply)], typed=Typed())


def _list(db: sqlite3.Connection, user_id: str) -> list[dict]:
    return [
        {"id": id_, "character_id": character, "label": _LABELS[kind],
         "due_at": due_at, "status": status}
        for id_, character, kind, due_at, status in db.execute(
            "SELECT p.id, c.character_id, p.kind, p.due_at, p.status FROM promises p"
            " JOIN conversations c ON c.id = p.conversation_id WHERE c.user_id = ?"
            " ORDER BY p.status != 'pending', p.due_at, p.id", (user_id,),
        )
    ]


def _cancel(db: sqlite3.Connection, user_id: str, promise_id: int) -> bool:
    return db.execute(
        "UPDATE promises SET status = 'cancelled' WHERE id = ? AND status = 'pending'"
        " AND conversation_id IN (SELECT id FROM conversations WHERE user_id = ?)",
        (promise_id, user_id),
    ).rowcount == 1


def _due(db: sqlite3.Connection, now: str) -> list[tuple[int, str]]:
    return db.execute(
        "SELECT id, conversation_id FROM promises WHERE status = 'pending' AND due_at <= ?"
        " ORDER BY due_at, id", (now,),
    ).fetchall()


def _deliver(db: sqlite3.Connection, promise_id: int, now: str) -> None:
    from eidolon.reply_format import Segment
    from eidolon.store import insert_reach_out, read_ended

    row = db.execute(
        "SELECT p.conversation_id, p.kind, u.banned_at FROM promises p"
        " JOIN conversations c ON c.id = p.conversation_id JOIN users u ON u.id = c.user_id"
        " WHERE p.id = ? AND p.status = 'pending' AND p.due_at <= ?", (promise_id, now),
    ).fetchone()
    if row is None:
        return
    conversation_id, kind, banned = row
    if banned or read_ended(db, conversation_id) is not None:
        db.execute("UPDATE promises SET status = 'cancelled' WHERE id = ?", (promise_id,))
        return
    insert_reach_out(db, conversation_id, [Segment(zh=_ARRIVALS[kind])], now)
    db.execute("UPDATE promises SET status = 'fulfilled' WHERE id = ?", (promise_id,))
