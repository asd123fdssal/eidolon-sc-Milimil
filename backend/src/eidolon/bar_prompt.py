"""The bar's prompt (ADR-0020's layout, its own and not the text turns'), the same four parts
in every call of a visit:

1. what she is and how a visit is written, the same for every user's visits with her that
   day, marked for the service to cache: her sheet, her birthday, the world setting, the
   IF the bar is in and what it keeps to, how a visit goes and the output format;
2. this visit, the same for each of its calls: who the producer is, why she came and what
   she is to talk about, how many drinks she has, her affinity, what day it is, what she
   remembers of her visits with the producer before, her tastes at the bar and those of her
   character facts the topic finds (`bar_facts`);
3. what each call before asked for and what was written, the last marked for the service to
   cache;
4. what this call is to write: her coming in and ordering, her reaction to a drink and her
   next order, or her reaction to the last and her farewell, drunk from after the reaction
   on if that drink left her so; with her order card, and the drink served and how well.

No tool is offered, nothing is retrieved but her facts; neither the conversations nor her
memories are told of. Nor is she told what else would have been right for an order.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from eidolon.affinity import day_of
from eidolon.bar_lines import Phrasing, Tier
from eidolon.bar_reply import BarLine
from eidolon.bar_rules import (
    LONG_AGO,
    NAMING,
    REGULAR_VISITS,
    Had,
    Order,
    Reason,
    Serving,
    Wrong,
    _FLAVORS_KO,
    _KINDS_KO,
)
from eidolon.bar_visits import Mood, Topic
from eidolon.characters import Character
from eidolon.drink_catalog import Drink, DrinkCatalog, Served
from eidolon.llm import ChatMessage
from eidolon.today import always_known

_TOLERANCES = {"weak": "술에 약함", "medium": "보통", "strong": "술에 강함"}
MOODS: dict[Mood, str] = {
    "happy": "기쁨", "annoyed": "짜증", "tired": "피곤함", "down": "우울함", "calm": "차분함",
}
_TIERS: dict[Tier, str] = {"best": "가장 잘 맞음", "right": "주문에 맞음", "wrong": "주문과 다름"}

_IF = """\
# VA-283
이 이야기는 모두가 술을 마실 수 있는 나이가 되었다는 가정에서 출발해. 너는 여전히 283 프로덕션의 아이돌이고, 프로듀서는 여전히 네 프로듀서야. 프로듀서는 퇴근 후 VA-283이라는 작은 바에서 바텐더로 일해. 오늘 밤 너는 프로듀서를 만나러 이곳에 왔어.
- 너나 다른 사람의 구체적인 나이를 말하거나 실제로는 미성년자라는 이야기를 꺼내지 마. 프로듀서가 여기서 바텐더로 일하는 이유도 설명하지 마.
- 취했을 때는 말이 많아지고, 졸리고, 감정의 기복이 생기고, 속마음을 조금 털어놓는 정도로 표현해. 연애나 성적인 분위기로 이어 가지 마. 캐릭터 설정상 하지 말아야 할 말은 취해도 하지 마.
- 너는 다른 곳에서 프로듀서와 무슨 이야기를 했는지 몰라. 오늘 밤 가게에서 일어난 일과 네가 기억하는 이전 방문만 다뤄."""

_WRITING = """\
# 방문 장면 작성
너와 바텐더인 프로듀서의 대사를 써. 매번 마지막 메시지에서 요청한 부분만 쓰고 멈춰서 프로듀서의 다음 행동을 기다려.
- 입장. 대사 5~7줄. 이전에 방문한 횟수에 맞게 인사하고, 방문 이유에 맞춰 기분을 정해. 방문 이유는 처음에 일부만 밝혀도 돼. 오늘이 네 생일이나 유닛 멤버의 생일이라면 여기서 한마디 언급해. 다른 사람의 생일이나 기념일은 일부러 꺼내지 말고 프로듀서가 먼저 말하면 응답해.
- 주문. 먼저 대사 1~2줄로 말을 꺼낸 뒤 주문 카드대로 원하는 음료를 말해. 실제로 주문하는 한두 줄에 order="true"를 붙여 이번 출력의 끝에 놓아. 원하는 음료의 조건은 그 한두 줄에서만 말해. 앞에서는 한 잔 하고 싶다는 말이나 지금 기분만 이야기해. 카드에 적힌 조건은 모두 말하고, 카드에 없는 조건은 보태지 마. 카드에 없으면 얼음 추가, 큰 잔, 특정 맛, 무알코올을 요구하지 마. 음료 설명을 보고 비유하는 것은 조건 추가로 보지 않아.
- 음료를 받은 뒤 반응. 대사 2~4줄. 주어진 판정에 따라 반응해. 주문에 맞는지는 판정대로 쓰고 직접 판단하지 마. 주문과 다르면 한두 마디 불평하고 평소처럼 대화를 이어 가. 다시 만들어 달라고 하지 마.
- 잡담. 대사 8~12줄로 주어진 화제를 이야기하면서 방문 이유도 조금 더 깊게 말해. 마지막 잔 뒤의 잡담은 4~6줄로 짧게 써.
- 작별 인사. 대사 2~4줄. 방문 이유를 마무리하고, 들어왔을 때와 달라진 기분을 드러내. 오늘 마신 음료가 어땠는지 한마디 하고, 다음에 또 오겠다고 해도 돼.
- 대사 수는 너와 프로듀서의 대사를 합한 수야. 입장, 반응, 작별 인사에는 프로듀서의 대사가 한두 줄씩 들어가. 잡담에서는 서로 말을 주고받아. 프로듀서는 맞장구치거나 되묻고 자기 생각과 오늘 있었던 소소한 일을 말해. 잡담 대사 가운데 30~40%는 프로듀서의 몫이야. 네 대사만 여러 줄 연달아 쓰지 마. 프로듀서는 네 음료를 대신 고르거나 주문을 제안하지 않고 한국어로만 말해.
- 선택지를 쓰거나 프로듀서의 결정을 대신하지 마. 음료를 만들고 내는 일은 프로듀서가 직접 하므로 그 행동을 써 주지 마.
- 오늘과 오늘 밤에 있었던 소소한 일이나 기분은 즉흥적으로 정해도 돼. 과거 경험과 가족, 유닛 멤버, 다른 아이돌의 이름과 관계, 설정은 캐릭터 설정과 ‘캐릭터 자료’에 있는 내용만 써. 자료에 없는 부분은 구체적인 이름이나 사건을 지어내지 말고 두루뭉술하게 이야기해."""

_FORMAT = """\
# 출력 형식
대사 한 줄마다 태그 한 묶음을 써. 네 대사는 일본어로 쓰고 한국어 자막을 붙여. 그 말을 할 때의 표정도 표시해. 프로듀서의 대사는 한국어로만 써.
<her emotion="happy"><ja>こんばんは。</ja><zh>안녕하세요.</zh></her>
<producer>어서 와요.</producer>
<her emotion="calm" order="true"><ja>甘いのを一杯。</ja><zh>달콤한 걸로 한 잔 주세요.</zh></her>
- 표정은 calm, happy, shy, surprised, sad, angry, thinking 중 하나만 써.
- <zh>는 기존 태그 이름이야. 그 안에는 자연스러운 한국어를 써. 일본어 대사의 내용을 빠짐없이 옮기고 내용을 보태지 마. 일본어 대사에는 영어를 섞지 마.
- 음료 이름은 일본어 대사에서 일본어 이름을 쓰고, 한국어 자막에서 번역하지 않은 영어 원래 이름을 써.
- 프로듀서의 대사는 앞 대사가 모두 일본어여도 한국어로만 써. 일본어를 쓰거나 <ja>, <zh> 태그 또는 인용부호를 붙이지 마.
- 정해진 태그와 그 안의 내용만 출력해. 행동이나 내레이션은 쓰지 마."""


@dataclass(frozen=True)
class Remembered:
    """What she remembers of her visits with the user done before this one."""

    visits: int
    last_left_at: datetime | None = None
    last_orders: tuple[Had, ...] = ()
    last_drunk: bool = False


def shared_prompt(character: Character, world_prompt: str | None) -> str:
    """The first part: what every user's visits with her open with that day."""
    return "\n\n".join([*always_known(character, world_prompt), _IF, _WRITING, _FORMAT])


def visit_prompt(
    about_producer: str,
    reason: Reason,
    topic: Topic,
    cups: int,
    now_lines: Sequence[str],
    remembered: Remembered,
    now: datetime,
    character: Character,
    catalog: DrinkCatalog,
    facts: Sequence[str],
) -> str:
    """The second part: this visit, as it is at `now`, as she comes in, what she knows of
    now (`now_lines`, `her_now.HerNow`) in it, with those of her `facts` the topic found, best
    first."""
    if reason.job:
        why = (
            f"오늘 프로듀서가 잡아 준 일정을 마쳤어. ‘{reason.id}’({reason.note}). "
            "일을 마치고 가게에 왔어. 그 일을 어떻게 했는지에 맞춰 기분을 정해."
        )
    else:
        assert reason.mood is not None
        why = f"오늘 밤 방문 이유는 다음과 같아. {reason.note} 입장할 때의 기분은 {MOODS[reason.mood]}. "
    visit = [
        "# 이번 방문", why, f"잡담에서 이야기할 화제. {topic.note}", f"오늘 밤에는 {cups}잔을 마시고 나서 작별 인사를 할 거야.",
        *now_lines,
    ]
    parts = [
        about_producer, "\n".join(visit), _remembered(remembered, now, catalog),
        _tastes(character, catalog),
    ]
    if facts:
        parts.append(_facts(facts))
    return "\n\n".join(parts)


_KOREAN = "프로듀서의 대사는 한국어로만 써."


def opening_ask(order: Order) -> str:
    """The last part of the first call: her coming in and ordering."""
    return "\n\n".join([f"이번에는 가게에 들어와 첫 잔을 주문하는 부분을 써. {_KOREAN}", order_card(order)])


def serving_ask(serving: Serving, enjoy: str, order: Order) -> str:
    """The last part of a call after a drink is served her with the producer saying `enjoy`,
    another to come: her reaction, the talk and her next order."""
    return "\n\n".join([
        _served(serving, enjoy),
        f"이번에는 받은 음료에 반응한 뒤 잡담하고 다음 잔을 주문해. {_KOREAN}",
        order_card(order),
    ])


def farewell_ask(
    serving: Serving, enjoy: str, servings: Sequence[Serving], *, drunk: bool
) -> str:
    """The last part of the call after the last drink of `servings` is served her, the last
    she has, `drunk` or not: her reaction, a short talk and her farewell, drunk after her
    reaction if she is."""
    each = ", ".join(f"{i}번째 잔은 {_TIERS[s.tier]}" for i, s in enumerate(servings, 1))
    parts = [
        _served(serving, enjoy), f"이번에는 받은 음료에 반응한 뒤 짧게 잡담하고 작별 인사를 해. 더 주문하지 마. {_KOREAN}",
    ]
    if drunk:
        parts.append(
            "이 잔을 받은 뒤의 반응은 평소처럼 써. 반응을 마친 다음부터는 취한 상태야. 취한 채로 잡담하고 작별 인사를 해. "
            "말이 많아지고, 졸리고, 감정의 기복이 생기고, 속마음을 조금 털어놔."
        )
    parts.append(f"이번에 마신 잔별 판정은 {each}. 오늘 밤 너는 {'취했어' if drunk else '취하지 않았어'}.")
    return "\n\n".join(parts)


_PHRASINGS: dict[Phrasing, str] = {
    "name": "음료 이름을 직접 말해.",
    "name_big": "음료 이름을 직접 말하고 큰 잔으로 달라고 해.",
    "flavor": "원하는 맛만 말하고 어떤 음료인지는 말하지 마.",
    "kind": "원하는 음료 종류만 말하고 어떤 음료인지는 말하지 마. 남성적인 음료를 원할 때 ‘좀 더 독한 걸로’라고 하는 식으로 돌려 말해도 돼.",
    "conditions": "아래 조건을 모두 한꺼번에 말하고 어떤 음료인지는 말하지 마.",
    "analogy": (
        "음료 설명을 바탕으로 네 말로 비유해서 프로듀서가 어떤 음료인지 맞혀 보게 해. 설명을 그대로 베끼지 마. "
        "비유는 전부 order=\"true\"가 붙은 한두 줄에 담아. 앞에 나오는 대사로 나누어 쓰지 마."
    ),
    "my_favorite": "네가 좋아하는 걸로 한 잔 달라고 해. 이름을 말하지 않고 프로듀서가 네 취향을 기억하는지 살펴봐.",
    "your_call": "프로듀서에게 골라 달라고 하고 원하는 음료는 말하지 마.",
    "usual": "‘늘 마시던 걸로’ 달라고 해. 지난 방문 때 마신 음료를 가리키되 무슨 음료인지는 말하지 마.",
}


def order_card(order: Order) -> str:
    """What she is to order, and how: never what else would be right for it."""
    drink = order.target
    card = [
        "주문 카드",
        f"- 주문 방식: {_PHRASINGS[order.phrasing]}",
        f"- 음료: {drink.name}(일본어 이름 {drink.name_ja}), {_described(drink)}.",
    ]
    if order.phrasing == "analogy":
        card.append(f"- 설명: {drink.description}")
    if order.phrasing in NAMING:
        card.append(
            f"- 음료 이름을 말해. 일본어 대사에는 「{drink.name_ja}」, 한국어 자막에는 「{drink.name}」을 써."
        )
    else:
        card.append("- 음료 이름을 말하지 마. 일본어 대사와 한국어 자막에 어떤 음료 이름도 쓰지 마.")
    card.append(f"- 말해야 할 조건: {', '.join(order.words()) or '없음'}.")
    return "\n".join(card)


def rewrite_ask(ask: str, order: Order, before: Sequence[BarLine]) -> str:
    """`ask` again, but for her order alone, which named drinks where it should not, or not
    the one it should, after the lines `before` it, which stand."""
    drink = order.target
    naming = (
        f"음료 이름을 꼭 말해. 일본어 대사에는 「{drink.name_ja}」, 한국어 자막에는 「{drink.name}」을 써."
        if order.phrasing in NAMING else "일본어 대사와 한국어 자막에 어떤 음료 이름도 쓰지 마."
    )
    written = "\n".join(line.written() for line in before)
    return "\n\n".join([
        ask,
        *([f"앞부분은 이미 이렇게 썼어. 다시 쓰지 마.\n{written}"] if before else []),
        "이어서 쓴 주문 대사 한두 줄이 조건에 맞지 않아. 이번에는 주문 대사 한두 줄만 다시 쓰고 order=\"true\"를 붙여. 다른 내용은 쓰지 마. "
        + naming,
    ])


def prompt(
    shared: str, visit: str, written: Sequence[tuple[str, Sequence[BarLine]]], ask: str
) -> list[ChatMessage]:
    """The prompt of a call of a visit, after the calls `written`, each with what it asked
    for and what came of it."""
    messages = [ChatMessage("system", shared, cache_breakpoint=True), ChatMessage("system", visit)]
    for asked, lines in written:
        messages.append(ChatMessage("user", asked))
        messages.append(ChatMessage("assistant", "\n".join(line.written() for line in lines)))
    if written:  # what the next call opens with too, for a service to cache
        messages[-1] = ChatMessage("assistant", messages[-1].content, cache_breakpoint=True)
    messages.append(ChatMessage("user", ask))
    return messages


def _described(drink: Drink) -> str:
    return f"맛은 {_FLAVORS_KO[drink.flavor]}, 종류는 {_KINDS_KO[drink.kind]}"


def _served(serving: Serving, enjoy: str) -> str:
    served = serving.served
    lines = [
        f"프로듀서가 {_glass(served)} 한 잔을 내고 이렇게 말했어. 「{enjoy}」",
        f"판정: {_TIERS[serving.tier]}.",
    ]
    if serving.wrong is not None:
        lines.append(_wrong(serving.wrong, served))
    elif served.drink.id != serving.order.target.id:
        lines.append("주문 카드에 적힌 음료와 달라도 네가 원하는 조건에는 맞아. 생각한 것과 다른 음료가 나왔다고 말하지 마.")
    return "\n".join(lines)


def _glass(served: Served) -> str:
    drink = served.drink
    alcohol = "알코올 함유" if served.alcoholic else "무알코올"
    big = ", 큰 잔" if served.big else ""
    return f"{drink.name}({_described(drink)}{big}, {alcohol})"


_WRONGS: dict[Wrong, str] = {
    "not_usual": "틀린 이유: 늘 마시던 걸 달라고 했는데 지난번과 다른 음료가 나왔어.",
    "flavor_only": "틀린 이유: 맛은 맞지만 종류가 달라.",
    "kind_only": "틀린 이유: 종류는 맞지만 맛이 달라.",
    "off": "틀린 이유: 네가 원한 것과 전혀 달라.",
}


def _wrong(wrong: Wrong, served: Served) -> str:
    if wrong == "disliked":
        return (
            f"틀린 이유: 네가 싫어하는 {_FLAVORS_KO[served.drink.flavor]}이 나는 음료야. "
            "싫은 기색을 분명히 드러내되 프로듀서를 내쫓거나 화를 내며 돌아서지는 마."
        )
    if wrong == "alcohol":
        return "틀린 이유: 무알코올로 달라고 했는데 알코올이 들어 있어. 싫은 기색을 분명히 드러내되 프로듀서를 내쫓거나 화를 내며 돌아서지는 마."
    return _WRONGS[wrong]


def _remembered(remembered: Remembered, now: datetime, catalog: DrinkCatalog) -> str:
    lines = ["# VA-283 방문 기록"]
    if remembered.visits == 0 or remembered.last_left_at is None:
        lines.append("VA-283에는 처음 왔어.")
        return "\n".join(lines)
    if remembered.visits >= REGULAR_VISITS:
        lines.append(f"여기 단골이야. 지금까지 {remembered.visits}번 왔어.")
    else:
        lines.append(f"지금까지 {remembered.visits}번 왔어.")
    days = (day_of(now) - day_of(remembered.last_left_at)).days
    lines.append(_ago(days))
    if now - remembered.last_left_at > LONG_AGO:
        lines.append("오랜만에 왔어. 들어오면서 오랜만이라고 인사해도 돼.")
    each = ", ".join(
        f"{i}번째 잔은 {_name(catalog, h.target)} 주문, 프로듀서가 낸 음료는 {_name(catalog, h.served)}"
        f"{'(큰 잔)' if h.big else ''}, {_TIERS[h.tier]}"
        for i, h in enumerate(remembered.last_orders, 1)
    )
    lines.append(f"지난 주문: {each}.")
    lines.append(
        "지난번에는 취했어. 한마디 언급해도 되지만, 그 일 때문에 무알코올 음료만 주문하지는 않아." if remembered.last_drunk
        else "지난번에는 취하지 않았어."
    )
    lines.append("무슨 이야기를 나눴는지는 기억나지 않아.")
    return "\n".join(lines)


def _name(catalog: DrinkCatalog, id: str) -> str:
    """A drink's name, or its identifier if the catalog no longer has it."""
    drink = catalog.drinks.get(id)
    return drink.name if drink else id


def _ago(days: int) -> str:
    if days < 2:
        return f"지난 방문은 {'오늘 조금 전이야' if days == 0 else '어제야'}."
    return f"지난 방문은 {days}일 전이야."


def _tastes(character: Character, catalog: DrinkCatalog) -> str:
    lines = [
        "# 바에서의 취향",
        f"좋아하는 맛: {', '.join(_FLAVORS_KO[f] for f in character.bar_flavors)}.",
    ]
    if character.bar_kind:
        lines.append(f"좋아하는 종류: {_KINDS_KO[character.bar_kind]}.")
    favorites = ", ".join(catalog.drinks[d].name for d in character.bar_favorites)
    lines.append(f"즐겨 마시는 음료: {favorites}.")
    if character.bar_disliked_flavor:
        lines.append(f"싫어하는 맛: {_FLAVORS_KO[character.bar_disliked_flavor]}.")
    if character.bar_tolerance:
        lines.append(f"주량: {_TOLERANCES[character.bar_tolerance]}.")
    lines.append(
        "잡담할 때 이 내용을 조금씩 자연스럽게 드러내서 프로듀서가 취향을 차차 알아가게 해. 한꺼번에 말하지 말고, "
        f"「{_KINDS_KO['girly']}」「{_KINDS_KO['promo']}」 같은 메뉴 분류명으로 네 취향을 말하지 마."
    )
    return "\n".join(lines)



def _facts(facts: Sequence[str]) -> str:
    lines = [
        "# 캐릭터 자료",
        "캐릭터 자료는 너와 주변 인물에 관한 설정이야. 아래 내용은 이번 화제와 관련이 있을 수 있어. 이야기할 때 자료에 맞춰 말하고, 쓸 데가 없으면 언급하지 않아도 돼.",
    ]
    for fact in facts:
        lines += ["", fact]
    return "\n".join(lines)
