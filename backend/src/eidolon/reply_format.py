"""The structured reply format and its streaming parser (ADR-0001).

The chat model answers in segments, each a Japanese line followed by its Chinese
subtitle:

    <ja>こんにちは、プロデューサーさん！</ja><zh>你好，制作人！</zh>

The parser turns a stream of arbitrary text chunks into per-segment deltas as soon
as they arrive, so Japanese text can reach TTS before the reply is finished. It also
says when each segment is complete: once its subtitle closes, the next segment opens
(the model skipped the subtitle), or the stream ends. The segments keep what the model
wrote; the deltas show it without delivery cues, and the Japanese is voiced with them
(see `delivery_cues`).

Before her first segment, in a turn she may send a photo in, she can write a photo tag
(GLOSSARY.md「照片」), `<photo>…</photo>`: the parser hands what it says over the moment it
closes (`PhotoTagged`), apart from the segments, neither shown nor voiced. One written
anywhere else, between segments or in the middle of her words, or after the first, is left
out of the reply as if never written.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from eidolon.config import FishAudioModel
from eidolon.delivery_cues import TAG_READERS, CueFilter

Lang = Literal["ja", "zh"]

_FORMAT = """\
# 답변 형식
각 문단에 캐릭터의 일본어 대사를 먼저 쓰고, 이번 턴에서 지정한 언어로 빠짐없이 번역하세요. 자막에는 <zh> 태그를 사용하세요:
<ja>일본어 원문</ja><zh>번역문</zh>
- 각 문단에서 두 태그를 모두 닫고 태그 안에서 줄을 바꾸지 마세요. 대사와 자막만 출력하되 허용된 음성 지시나 사진은 지정된 형식으로 쓰세요.
- 일본어에는 자연스러운 가나, 한자와 문장부호를 사용하세요. 번역은 문장별로 대응하며 화자, 행동, 말투와 높임말을 유지하세요.
- 프로듀서의 말을 일본어 대사에 그대로 옮기거나 음성 지시를 자막에 넣지 마세요.

# 답변 길이
실제로 마주 보고 대화하듯 상대의 말에 보통 한두 문장으로 답하세요.
- 평소에는 한두 문단으로 쓰고 각 문단은 짧은 구어체 문장 하나로 구성하세요. 긴 문장이나 여러 일을 한 문단에 담는 일, 「첫째… 둘째…」 같은 정리된 표현을 피하세요.
- 이야기를 들려 달라는 요청이나 과거 회상에는 조금 더 말해도 되지만 네 문단 정도를 넘기지 마세요. 자연스럽게 멈출 곳에서 멈추고 나머지는 질문을 기다리세요.
- 매번 질문으로 끝내지 말고 할 말을 마치면 자연스럽게 멈추세요.
- 상대가 한 번에 여러 가지를 물으면 빠뜨리지 말고 각각 한 문장으로 간단히 답하세요. 이때는 두 문단을 넘어도 됩니다.
- 말의 양과 말투는 캐릭터 설정을 따르세요. 여기서는 한 번에 말하는 길이만 정합니다.

# 감정과 말투
일본어의 리듬은 캐릭터 설정과 현재 감정에 맞추세요. 어휘, 어미와 문장부호로 감정을 자연스럽게 표현하세요. 보통의 짧은 문장에는 일반 문장부호를 쓰고, 설정이나 감정상 망설임이 필요할 때만 멈춤을 넣으세요.
"""

_CUES = """\
일본어 원문은 소리 내어 읽습니다. 감정이 뚜렷한 문단에는 대괄호로 짧은 영어 연기 지시를 붙여도 됩니다. 문단 앞에 붙이면 문단 전체, 문장 중간에 붙이면 뒤쪽에 적용됩니다. 평범한 대화나 사실 전달에는 지시를 생략하세요. 보통 답변의 한두 문단에만 필요합니다.
<ja>[shyly] ありがとう。</ja>
<ja>そっか。[disappointed] 行けないんだ。</ja>
[happily] [excitedly] [shyly] [embarrassed] [sadly] [disappointed] [sulking] [angrily] [worried] [surprised] [gently] [teasing] [whispering] [laughing] [sleepy] 등을 쓰거나, [laughing nervously]처럼 영어 네 단어 이내로 직접 표현하세요.
- 문단 하나당 지시 두 개까지 쓰세요. 필요한지 확신이 없으면 생략하세요.
- 지시는 <ja>에만 쓰고 <zh>에는 대사의 번역만 쓰세요.
- 지시는 영어를 대괄호로 묶으세요."""

_DIRECTED_CUES = """\
일본어 원문은 연기 지시에 맞춰 소리 내어 읽습니다. 감정이 뚜렷한 문단에는 다음과 같이 지시를 붙여도 됩니다.
- 영어 지시를 대괄호로 묶으세요. 문단 앞에 쓰면 문단 전체, 문장 중간에 쓰면 그 뒤에 적용됩니다. 배우에게 설명하듯 문장을 써도 되며 영어 열 단어 이내로 쓰세요.
- 웃음, 한숨, 들숨, 멈춤은 해당 위치에 [small laugh] [sigh] [shaky breath] [pause]처럼 표시하세요.
- 몇 단어에만 적용할 때는 <whisper>속삭임</whisper>, <emphasis>강조</emphasis>, <soft>부드럽게</soft>, <fast>빠르게</fast>, <slow>느리게</slow>, <stress>힘주어</stress>, <forceful>단호하게</forceful>처럼 태그로 묶으세요. 같은 문장 안에서 태그를 닫으세요.
평범한 대화나 사실 전달에는 생략하세요. 보통 답변의 한두 문단에만 필요합니다.
<ja>[shyly, glancing away] ありがとう。</ja>
<ja>そっか。[trying to hide her disappointment] 行けないんだ。</ja>
<ja>[small laugh] これ、<whisper>みんなには内緒</whisper>だよ？</ja>
- 문단 하나당 지시는 두세 곳까지만 쓰세요. 필요한지 확신이 없으면 생략하세요.
- 지시는 <ja>에만 쓰고 <zh>에는 대사의 번역만 쓰세요.
- 영어 대괄호 지시와 위에 나온 태그만 사용하세요."""

FORMAT_INSTRUCTIONS = _FORMAT + _CUES
"""The reply format, for a turn whose reply is voiced, if at all, with a model that reads
only the cues in square brackets, and short ones best."""

DIRECTED_FORMAT_INSTRUCTIONS = _FORMAT + _DIRECTED_CUES
"""The reply format, for a turn voiced with a model that reads paired tags too, and
directions as long as a director's (`delivery_cues.TAG_READERS`)."""


_NAMES = """\
# 자막의 인물 이름
한국어 자막에서는 아래 이름 표기를 사용하세요.
{names}
- 그 외 인물은 통용되는 한국어 이름으로 쓰세요. 확실하지 않으면 원문의 일본어 표기를 유지하세요.
- 같은 인물의 이름은 대화 내내 일관되게 쓰세요."""


def names_instructions(names: Mapping[str, str]) -> str:
    """How the names in her subtitles are written: `names`, each as the deployment has it
    (`characters.Character.name_zh`), so that 「ルカ」 is 「路加」 and not what the model makes
    of the romaji.

    Kept beside the reply format, as it is the subtitle that carries them; the model heard
    the romaji only, and wrote 露卡 for ルカ (`.scratch/nsfw/`)."""
    written = "\n".join(f"- {ja} → {zh}" for ja, zh in names.items())
    return _NAMES.format(names=written)


def format_instructions(
    voiced_by: FishAudioModel | None, names: Mapping[str, str] | None = None
) -> str:
    """The reply format, for a turn voiced, or to be read aloud, with `voiced_by`; None for
    one not voiced at all. `names` is how her companions are written in the subtitles, if
    any."""
    base = DIRECTED_FORMAT_INSTRUCTIONS if voiced_by in TAG_READERS else FORMAT_INSTRUCTIONS
    if not names:
        return base
    return f"{base}\n\n{names_instructions(names)}"


@dataclass(frozen=True)
class SegmentDelta:
    segment: int
    lang: Lang
    text: str
    type: Literal["delta"] = field(default="delta", init=False)


@dataclass(frozen=True)
class SegmentComplete:
    """Segment `segment` has all it will get. Stays on the server: a call needs to know
    when a reply has a complete segment, the browser does not."""

    segment: int
    type: Literal["segment-complete"] = field(default="segment-complete", init=False)


@dataclass(frozen=True)
class SpeechDelta:
    """More of segment `segment`'s Japanese to voice, sent along with the `SegmentDelta`
    that shows it: the same words, but with their delivery cues. Stays on the server."""

    segment: int
    text: str
    type: Literal["speech-delta"] = field(default="speech-delta", init=False)


@dataclass(frozen=True)
class PhotoTagged:
    """She wrote a photo tag at the front of her reply: what it says, between `<photo>` and
    `</photo>`, as she wrote it. Stays on the server."""

    tag: str
    type: Literal["photo-tagged"] = field(default="photo-tagged", init=False)


ParserEvent = SegmentDelta | SpeechDelta | SegmentComplete | PhotoTagged

_PHOTO: Literal["photo"] = "photo"
_TAGS = ("<ja>", "<zh>", "<ko>", f"<{_PHOTO}>")


@dataclass
class Segment:
    ja: str = ""
    zh: str = ""


_KANA = re.compile(r"[\u3040-\u309f\u30a0-\u30ff]")
_KANA_IN_CUES = re.compile(r"\[[^\]]*\]")


def is_japanese(text: str) -> bool:
    """Whether `text` is Japanese at all: it holds any kana once the delivery cues are set
    aside.

    Asked of a reply before it is kept, as the model drifts into the language of the history
    when every turn of it has been Chinese: 「这么晚了，制作人还没睡呀」 came back under `<ja>`
    for a whole conversation of them (`.scratch/nsfw/`). Tags can be right and the words
    still wrong; kana is what only Japanese has."""
    return bool(_KANA.search(_KANA_IN_CUES.sub("", text)))


@dataclass
class ReplyParser:
    segments: list[Segment] = field(default_factory=list)
    _subtitle_close: str = "</zh>"
    _buffer: str = ""
    _inside: Lang | Literal["photo"] | None = None
    _photo: str = ""  # the open photo tag's content
    _photo_kept: bool = False  # whether the open photo tag is the one at the front
    _photo_seen: bool = False
    _resume: Lang | None = None  # the line the open photo tag was written in the middle of
    _stray: str = ""
    _said_complete: int = 0  # how many segments are known to be complete
    _line: CueFilter = field(default_factory=CueFilter)  # the open tag's content
    _events: list[ParserEvent] = field(default_factory=list)

    @property
    def complete(self) -> list[Segment]:
        """The segments said to be complete so far, leaving out any half-written one."""
        return self.segments[: self._said_complete]

    def feed(self, chunk: str) -> list[ParserEvent]:
        self._buffer += chunk
        while True:
            if self._inside is None:
                if not self._open_next_tag():
                    return self._hand_over()
            elif self._inside == _PHOTO:
                if not self._take_photo():
                    return self._hand_over()
                self._inside, self._resume = self._resume, None
            else:
                closed = self._take_content(self._inside)
                if self._inside == _PHOTO:  # written in the middle of her words
                    continue
                if not closed:
                    return self._hand_over()
                self._end_line(self._inside)
                if self._inside == "zh":
                    self._complete_up_to(len(self.segments))
                self._inside = None

    def finish(self) -> list[ParserEvent]:
        """Flush what is left at the end of a stream; the parser can then go on with the
        next stream of the same reply. A reply that ignored the format becomes one
        Japanese segment; a photo tag left open is left out."""
        if self._inside == _PHOTO:
            self._photo = ""
            if self._resume is not None:
                self._end_line(self._resume)
        elif self._inside is not None:
            keep = _partial_suffix(self._buffer, self._closing_tags(self._inside))
            text = self._buffer[: len(self._buffer) - keep]
            if text:
                self._append(self._inside, text)
            self._end_line(self._inside)
        elif not self.segments and (self._stray + self._buffer).strip():
            self._append("ja", (self._stray + self._buffer).strip())
            self._end_line("ja")
        self._buffer, self._inside, self._stray, self._resume = "", None, "", None
        self._complete_up_to(len(self.segments))
        return self._hand_over()

    def _open_next_tag(self) -> bool:
        names: tuple[Lang | Literal["photo"], ...] = ("ja", "zh", _PHOTO)
        starts: list[tuple[int, Lang | Literal["photo"]]] = [
            (i, name) for name in names if (i := self._buffer.find(f"<{name}>")) >= 0
        ]
        ko = self._buffer.find("<ko>")
        if ko >= 0:
            starts.append((ko, "zh"))
        if not starts:
            keep = _partial_suffix(self._buffer, _TAGS)
            self._stray += self._buffer[: len(self._buffer) - keep]
            self._buffer = self._buffer[len(self._buffer) - keep :]
            return False
        start, lang = min(starts)
        if lang == "zh":
            self._subtitle_close = "</ko>" if start == ko else "</zh>"
        self._stray += self._buffer[:start]
        self._buffer = self._buffer[start + len(f"<{lang}>") :]
        if lang == _PHOTO:
            front = not self.segments and not self._photo_seen and not self._stray.strip()
            self._inside, self._photo, self._photo_kept = _PHOTO, "", front
            self._photo_seen = True
            return True
        if lang == "ja" or not self.segments or self.segments[-1].zh:
            self._complete_up_to(len(self.segments))
            self.segments.append(Segment())
        self._inside = lang
        self._line = CueFilter()
        return True

    def _closing_tags(self, lang: Lang) -> tuple[str, ...]:
        if lang == "ja":
            return ("</ja>",)
        # Some model replies close a Korean subtitle with the Japanese closing tag.
        return (self._subtitle_close, "</ja>") if self._subtitle_close == "</ko>" else ("</zh>",)

    def _take_content(self, lang: Lang) -> bool:
        """Take what there is of the open tag's content, up to a photo tag written in it, if
        one is, which it opens; True if the tag closed."""
        closing_tags = self._closing_tags(lang)
        photo = f"<{_PHOTO}>"
        end, close = min(
            ((index, tag) for tag in closing_tags if (index := self._buffer.find(tag)) >= 0),
            default=(-1, ""),
        )
        opens = self._buffer.find(photo)
        if opens >= 0 and (end < 0 or opens < end):
            if text := self._buffer[:opens]:
                self._append(lang, text)
            self._buffer = self._buffer[opens + len(photo) :]
            self._inside, self._photo, self._photo_kept = _PHOTO, "", False
            self._photo_seen, self._resume = True, lang
            return False
        closed = end >= 0
        if not closed:
            end = len(self._buffer) - _partial_suffix(self._buffer, (*closing_tags, photo))
        text = self._buffer[:end]
        self._buffer = self._buffer[end + len(close) :] if closed else self._buffer[end:]
        if text:
            self._append(lang, text)
        return closed

    def _take_photo(self) -> bool:
        """Take what there is of the photo tag's content; True if the tag closed, when the one
        at the front is handed over."""
        close = f"</{_PHOTO}>"
        end = self._buffer.find(close)
        if end < 0:
            end = len(self._buffer) - _partial_suffix(self._buffer, (close,))
            self._photo += self._buffer[:end]
            self._buffer = self._buffer[end:]
            return False
        self._photo += self._buffer[:end]
        self._buffer = self._buffer[end + len(close) :]
        if self._photo_kept:
            self._events.append(PhotoTagged(self._photo))
        self._photo = ""
        return True

    def _append(self, lang: Lang, text: str) -> None:
        if not self.segments:
            self.segments.append(Segment())
        segment = self.segments[-1]
        if lang == "zh":
            # Include the previous character so token boundaries do not affect spacing.
            prior = segment.zh[-1:]
            text = re.sub(r"(?<=[.!?])(?=[가-힣])", " ", prior + text)[len(prior):]
        setattr(segment, lang, getattr(segment, lang) + text)
        self._show(lang, *self._line.feed(text))

    def _end_line(self, lang: Lang) -> None:
        self._show(lang, *self._line.finish())
        self._line = CueFilter()

    def _show(self, lang: Lang, shown: str, voiced: str) -> None:
        """Show what the reply's text has come to, and voice its Japanese."""
        if shown:
            self._events.append(SegmentDelta(len(self.segments) - 1, lang, shown))
        if lang == "ja" and voiced:
            self._events.append(SpeechDelta(len(self.segments) - 1, voiced))

    def _complete_up_to(self, segments: int) -> None:
        """Say the first `segments` segments are complete, those not said to be already."""
        self._events += [SegmentComplete(i) for i in range(self._said_complete, segments)]
        self._said_complete = max(self._said_complete, segments)

    def _hand_over(self) -> list[ParserEvent]:
        """The events since the last were handed over."""
        events, self._events = self._events, []
        return events


_PAUSES = re.compile(r"[…⋯]+|\.{3,}|．{3,}")
_SENTENCE_MARKS = "、。！？!?，,.：:；;"


def _normalize_pauses(text: str, comma: str, stop: str) -> str:
    """Leave the words of past spoken lines in the prompt without teaching their pauses."""
    def replace_pause(match: re.Match[str]) -> str:
        before = text[:match.start()].rstrip()
        after = text[match.end():].lstrip()
        if not before or before[-1] in _SENTENCE_MARKS or (after and after[0] in _SENTENCE_MARKS):
            return ""
        return comma if after else stop

    return _PAUSES.sub(replace_pause, text).strip()


def format_reply(
    segments: list[Segment], photo_tag: str | None = None, photo_failed: bool = False,
    *, normalize_pauses: bool = False,
) -> str:
    """Write segments back in the reply format, after the photo tag she sent with them if
    any, e.g. for earlier replies in the prompt; that of a photo not sent after all marked
    `status="failed"`. A conversation can replay the words with ordinary punctuation so
    past pauses do not accumulate in new replies.
    """
    marked = ' status="failed"' if photo_failed else ""
    photo = f"<{_PHOTO}{marked}>{photo_tag}</{_PHOTO}>" if photo_tag is not None else ""
    if normalize_pauses:
        segments = [
            Segment(_normalize_pauses(s.ja, "、", "。"), _normalize_pauses(s.zh, ",", "."))
            for s in segments
        ]
    return photo + "".join(f"<ja>{s.ja}</ja><zh>{s.zh}</zh>" for s in segments)


def _partial_suffix(text: str, tags: tuple[str, ...]) -> int:
    """Length of the longest suffix of `text` that could be the start of one of `tags`."""
    for size in range(min(len(text), max(len(t) for t in tags) - 1), 0, -1):
        if any(t.startswith(text[-size:]) for t in tags):
            return size
    return 0
