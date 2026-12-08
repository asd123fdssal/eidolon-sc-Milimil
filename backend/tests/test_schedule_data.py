"""A producer's schedule is theirs (GLOSSARY.md「日程」): deleted with all their data, while
each week's jobs, the same for everyone, stay; deleting one of their conversations leaves it
be."""

import sqlite3
from datetime import date
from pathlib import Path

from eidolon.config import Settings
from tests.conftest import ClientFactory
from tests.fakes import FakeClock, FakeLLM
from tests.test_conversation_events import hang_up
from tests.test_delete_account import user_id
from tests.test_reach_outs import backend_of
from tests.test_schedule_saving import WEDNESDAY_AFTERNOON, WEEK, placed, publish, save
from tests.test_schedule_weeks import schedule
from tests.test_text_turn import send_turn, start_conversation

REPLY = ["<ja>はいっ</ja><zh>好的</zh>"]


def counts(database: Path) -> tuple[int, int]:
    """How many placements there are, and how many of the weeks' jobs."""
    with sqlite3.connect(database) as db:
        return tuple(
            db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("schedule_placements", "weekly_jobs")
        )


async def test_deleting_the_user_deletes_their_schedule_and_leaves_the_weeks_jobs(
    make_client: ClientFactory, settings: Settings
):
    clock = FakeClock(WEDNESDAY_AFTERNOON)
    client = make_client(FakeLLM(), clock=clock)
    friend = make_client(FakeLLM(), "friend", clock=clock)
    publish(settings.database_path, WEEK, ("lesson", 1, None))
    for each in (client, friend):
        await save(each, WEEK, placed("lesson", 4, 0))

    res = await client.post("/api/account/delete", json={"confirm": True})

    assert res.status_code == 204
    assert counts(settings.database_path) == (1, 1)
    assert (await schedule(friend))["this_week"]["placements"] == [placed("lesson", 4, 0)]


async def test_deleting_a_conversation_leaves_the_schedule(
    make_client: ClientFactory, settings: Settings
):
    client = make_client(FakeLLM(REPLY), clock=FakeClock(WEDNESDAY_AFTERNOON))
    publish(settings.database_path, WEEK, ("lesson", 1, None))
    await save(client, WEEK, placed("lesson", 4, 0))
    past = await start_conversation(client)
    await send_turn(client, past, "周五上午有课吧")
    hang_up(settings.database_path, past)
    await start_conversation(client)

    assert (await client.delete(f"/api/conversations/{past}")).status_code == 204
    assert (await schedule(client))["this_week"]["placements"] == [placed("lesson", 4, 0)]


async def test_legacy_job_text_is_localized_without_changing_snapshots_or_placements(
    make_client: ClientFactory, settings: Settings
):
    client = make_client(FakeLLM(), clock=FakeClock(WEDNESDAY_AFTERNOON))
    producer = user_id(settings.database_path, "producer")
    rows = [
        ("kept", "vocal-lesson", "声乐课", "跟老师练发声，重点是新歌高音的部分。"),
        ("pending", "dance-lesson", "舞蹈课", "이번 주만 쓰는 메모"),
        ("renamed", "acting-lesson", "특별 연기 레슨", "练台词和即兴表演，老师会当场点评。"),
        ("custom", "my-lesson", "声乐课", "跟老师练发声，重点是新歌高音的部分。"),
    ]
    with sqlite3.connect(settings.database_path) as db:
        db.executemany(
            "INSERT INTO weekly_jobs (id, listed_id, name, note, position, week, character_id,"
            " category, length, slots) VALUES (?, ?, ?, ?, ?, ?, 'mano', 'private', 1, NULL)",
            [(*row, n, WEEK) for n, row in enumerate(rows)],
        )
        db.execute(
            "INSERT INTO schedule_placements (user_id, week, job_id, day, slot, saved_at)"
            " VALUES (?, ?, 'kept', 4, 0, ?)",
            (producer, WEEK, WEDNESDAY_AFTERNOON.isoformat()),
        )

    week = (await schedule(client))["this_week"]
    assert week["placements"] == [placed("kept", 4, 0)]
    assert [(j["id"], j["name"], j["note"]) for j in week["jobs"]] == [
        ("kept", "보컬 레슨", "선생님과 발성을 연습하며 신곡의 고음 구간을 집중적으로 익힌다."),
        ("pending", "댄스 레슨", "이번 주만 쓰는 메모"),
        ("renamed", "특별 연기 레슨", "대사와 즉흥 연기를 연습하고 선생님에게 바로 피드백을 받는다."),
        ("custom", "声乐课", "跟老师练发声，重点是新歌高音的部分。"),
    ]
    assert all(j["category"] == "private" for j in week["jobs"])
    schedules = backend_of(client).schedules
    hers = await schedules.hers(producer, "mano", None)
    assert hers is not None and [entry.job.shown() for entry in hers.jobs] == week["jobs"][:1]
    done = await schedules.done_on(producer, date(2026, 9, 25))
    assert [entry.job.shown() for entry in done["mano"]] == week["jobs"][:1]
    assert (await save(client, WEEK, placed("pending", 5, 0))).json()["saved"] == [
        placed("pending", 5, 0)
    ]
    assert (await schedule(client))["this_week"]["placements"] == [
        placed("kept", 4, 0), placed("pending", 5, 0)
    ]
    with sqlite3.connect(settings.database_path) as db:
        assert db.execute(
            "SELECT id, listed_id, name, note FROM weekly_jobs WHERE week = ? ORDER BY position",
            (WEEK,),
        ).fetchall() == rows
