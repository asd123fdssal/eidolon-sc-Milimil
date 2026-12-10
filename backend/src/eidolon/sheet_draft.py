"""Drafting a character sheet from the story corpus with the background model.

Only the episodes the character is cast in are material. When they fit in one request
the background model reads them all and writes the draft; when they do not, it first
takes notes on them batch by batch (and on its notes, until they fit), and writes the
draft from the notes. If even that would take too many requests, episodes are sampled
evenly across the corpus first.

The draft has a section for each part a sheet needs and starts with `DRAFT_MARKER`, so it
is plainly a draft until an administrator has reviewed it and removed the line. A sheet
that has no marker has been reviewed, and is only replaced when asked to.
"""

import logging
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from eidolon.characters import DRAFT_MARKER, Character, is_draft
from eidolon.corpus import Episode, StoryCorpus
from eidolon.llm import ChatLLM, ChatMessage

log = logging.getLogger(__name__)

SECTIONS = ("신분", "일인칭", "다른 인물을 부르는 호칭", "말버릇", "유닛 멤버와의 관계", "엄격한 규칙")
"""The parts of a character sheet, each a `##` section of the draft. Who is in which unit
is the world setting's to say, so a sheet has her relations with her partners, not a list
of members."""

DEFAULT_BUDGET = 40_000
"""How much material, in characters, goes into one request to the background model."""
MIN_BUDGET = 100
"""Below this, not even one line of an episode fits."""
MAX_BATCHES = 20
"""The most batches of episodes the background model takes notes on for one draft."""
_MISSING = "(추가 자료 필요)"


class SheetReviewed(RuntimeError):
    """The file exists and is a reviewed sheet; replacing it needs `overwrite`."""


class CannotWrite(RuntimeError):
    """The draft's file cannot be written, e.g. on a read-only mount."""


class NoEpisodes(RuntimeError):
    """The character is cast in no episode, so there is nothing to draft from."""


@dataclass(frozen=True)
class DraftReport:
    episodes_cast: int
    """How many episodes the character is cast in."""
    episodes_read: int
    """How many of them the background model read; fewer when they had to be sampled."""
    requests: int
    """How many requests the background model answered."""


async def draft_sheet(
    character: Character,
    corpus: StoryCorpus,
    background_llm: ChatLLM,
    *,
    output: Path | None = None,
    overwrite: bool = False,
    budget: int = DEFAULT_BUDGET,
) -> DraftReport:
    """Draft `character`'s sheet and write it to her sheet file, or to `output`."""
    if budget < MIN_BUDGET:
        raise ValueError(f"budget must be at least {MIN_BUDGET}")
    path = check_output(output or _sheet_path(character), overwrite)
    episodes = await corpus.list_episodes(character.id)
    if not episodes:
        raise NoEpisodes(f"剧情库里没有 {character.name} 出场的剧情，请先导入剧情并检查 speakers")

    read = _within_batch_limit([_episode_parts(e, budget) for e in episodes], budget)
    log.info("drafting %s from %d of the %d episodes she is cast in",
             character.name, len(read), len(episodes))
    drafter = _Drafter(character, background_llm, budget)
    material, kind = [part for parts in read for part in parts], "에피소드"
    while len(_joined(material)) > budget:
        material, kind = await drafter.take_notes(material, kind), "정리 메모"
    log.info("writing the draft from %d characters of %s", len(_joined(material)), kind)
    answer = await drafter.ask(_draft_instructions(character, kind), _joined(material))

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_draft(character, answer), encoding="utf-8")
    return DraftReport(len(episodes), len(read), drafter.requests)


def check_output(path: Path, overwrite: bool = False) -> Path:
    """`path`, if a draft may be written to it: it can be written, and it does not exist,
    is itself an unreviewed draft, or `overwrite` is set. Raises `SheetReviewed` or
    `CannotWrite` if not, before anything is spent on the draft."""
    if path.exists() and not overwrite and not is_draft(path.read_text(encoding="utf-8")):
        raise SheetReviewed(f"{path} 已存在且是校对过的人设")
    existing = next(p for p in (path, *path.parents) if p.exists())
    if not os.access(existing, os.W_OK) or (existing != path and not existing.is_dir()):
        raise CannotWrite(f"无法写入 {path}（{existing} 不可写，可以用 --output 写到别处）")
    return path


def _sheet_path(character: Character) -> Path:
    assert character.sheet_path is not None, "characters come from a configuration file"
    return character.sheet_path


class _Drafter:
    def __init__(self, character: Character, llm: ChatLLM, budget: int) -> None:
        self._character = character
        self._llm = llm
        self._budget = budget
        self.requests = 0

    async def take_notes(self, material: Sequence[str], kind: str) -> list[str]:
        """Notes on each batch of `material` that fits in one request."""
        batches = _batches(material, self._budget)
        notes = []
        for i, batch in enumerate(batches, 1):
            log.info("taking notes on batch %d of %d", i, len(batches))
            answer = await self.ask(_notes_instructions(self._character, kind), batch)
            # Kept short enough that several fit in a batch, so taking notes on notes ends.
            notes.append(answer.strip()[: self._budget // 3])
        return notes

    async def ask(self, instructions: str, material: str) -> str:
        prompt = [ChatMessage("system", instructions), ChatMessage("user", material)]
        self.requests += 1
        return "".join([c async for c in self._llm.stream(prompt) if isinstance(c, str)])


def _episode_parts(episode: Episode, budget: int) -> list[str]:
    """The episode as material: one text, or several each within `budget` if it is long."""
    header = f"## {episode.category}｜{episode.source}「{episode.title}」"
    parts: list[list[str]] = [[header]]
    size = len(header)
    for line in episode.lines:
        text = f"{line.speaker}：{line.ja}" if line.speaker else line.ja
        text = (f"{text}（{line.zh}）" if line.zh else text)[: budget - len(header) - 10]
        if size + len(text) + 1 > budget:
            parts.append([f"{header} (계속)"])
            size = len(parts[-1][0])
        parts[-1].append(text)
        size += len(text) + 1
    return ["\n".join(part) for part in parts]


def _within_batch_limit(episodes: list[list[str]], budget: int) -> list[list[str]]:
    """The episodes, or as many as fit in `MAX_BATCHES` batches, spread evenly over them."""
    while len(episodes) > 1:
        batches = len(_batches([p for parts in episodes for p in parts], budget))
        if batches <= MAX_BATCHES:
            break
        keep = max(1, len(episodes) * MAX_BATCHES // batches)
        episodes = [episodes[i * len(episodes) // keep] for i in range(keep)]
    return episodes


def _joined(material: Sequence[str]) -> str:
    return "\n\n".join(material)


def _batches(texts: Sequence[str], budget: int) -> list[str]:
    batches: list[list[str]] = [[]]
    size = 0
    for text in texts:
        if batches[-1] and size + len(text) > budget:
            batches.append([])
            size = 0
        batches[-1].append(text)
        size += len(text) + 2
    return ["\n\n".join(batch) for batch in batches]


def _notes_instructions(character: Character, kind: str) -> str:
    return f"""\
《아이돌 마스터 샤이니 컬러즈》의 {character.name_ko or character.name} 설정을 정리합니다. 아래는 이 인물이 등장하는 {kind}의 일부입니다.
신분과 경험, 일인칭, 프로듀서와 다른 인물을 부르는 호칭, 말버릇과 말투, 유닛 멤버 사이의 호칭과 관계, \
성격과 가치관, 절대 하지 않을 말과 행동을 한국어로 정리하세요.
호칭, 일인칭, 말버릇은 원문의 일본어 그대로 쓰고, 가능하면 출처가 되는 에피소드를 적으세요.
자료에서 확인할 수 있는 내용만 항목별로 출력하세요."""


def _draft_instructions(character: Character, kind: str) -> str:
    sections = "\n".join(f"## {s}" for s in SECTIONS)
    return f"""\
《아이돌 마스터 샤이니 컬러즈》의 {character.name_ko or character.name} 설정을 작성합니다. \
이 글은 해당 인물로 프로듀서(사용자)와 대화하는 모델의 시스템 지시에 들어갑니다.
아래 {kind}을 바탕으로 캐릭터 설정을 한국어 2인칭으로 작성하세요. 다음 소제목을 그대로 사용하세요.
{sections}

- 신분: 인물과 소속 사무소를 소개하고, 지금 프로듀서와 대화 중임을 명시하세요.
- 일인칭, 호칭, 말버릇: 일본어 원문을 그대로 쓰고 프로듀서와 다른 주요 인물의 호칭을 구분하세요.
- 유닛 멤버와의 관계: 멤버별로 서로를 부르는 방식과 관계를 적으세요. 멤버 목록은 다른 자료에 있으므로 생략하세요.
- 엄격한 규칙: 항상 해당 인물로 말하고 자신이 AI라고 말하지 않는 등 역할을 맡을 때 반드시 지킬 사항을 적으세요.
자료에 근거한 내용만 쓰세요. 근거가 없는 소제목에는 「{_MISSING}」라고 쓰세요. 지정한 부분만 출력하세요."""


_HEADING = re.compile(r"^#{2,3}\s*(.+?)\s*$", re.MULTILINE)


def _draft(character: Character, answer: str) -> str:
    """The sheet file: the marker, a title, and every section, filling in any the model
    left out."""
    body = re.sub(r"^```\w*\n|\n```\s*$", "", answer.strip()).strip()
    headings = [m.group(1) for m in _HEADING.finditer(body)]
    missing = [
        f"## {s}\n{_MISSING}" for s in SECTIONS if not any(h.startswith(s) for h in headings)
    ]
    parts = [DRAFT_MARKER, f"# 캐릭터 설정: {character.name_ko or character.name}", body, *missing]
    return "\n\n".join(p for p in parts if p) + "\n"
