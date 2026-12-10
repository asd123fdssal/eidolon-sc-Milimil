import { describe, expect, it } from "vitest";

import type { Achievement } from "@/lib/achievements";
import type { CalendarKind } from "@/lib/calendar";
import type { Her } from "@/lib/cycles";
import type { GiftState } from "@/lib/gifts";
import { type CalendarCardContext, type CyclesCardContext, playCards, type PlayContext } from "@/lib/playCards";

const BEFORE = "2026-10-20T08:00:00+00:00";
const AFTER = "2026-10-20T09:00:00+00:00";

function giftState(change: Partial<GiftState> = {}): GiftState {
  return {
    open: true,
    draws: 3,
    max_draws: 7,
    backpack: [],
    reset_cards: 0,
    next_draw_at: AFTER,
    resettable: [],
    characters: [],
    achievements: [],
    rewarded_at: null,
    ...change,
  };
}

function calendar(change: Partial<CalendarCardContext> = {}): CalendarCardContext {
  return {
    today: "2026-10-23",
    data: {
      characters: [
        { name: "櫻木真乃", birthday: "04-25" },
        { name: "樋口円香", birthday: "10-27" },
        { name: "福丸小糸", birthday: "10-27" },
      ],
      producerBirthday: { month: 11, day: 3 },
      holidays: [
        { date: "2026-11-03", name: "文化の日" },
        { date: "2027-01-01", name: "元日" },
      ],
    },
    shown: ["character", "producer", "holiday"],
    ...change,
  };
}

function context(change: Partial<PlayContext> = {}): PlayContext {
  return {
    state: giftState(),
    newRewards: false,
    achievementsSeenAt: null,
    calendar: calendar(),
    schedulePending: 0,
    cycles: null,
    bar: null,
    ...change,
  };
}

/** 合起来的一个成就：第一阶段在 `unlockedAt` 解锁（null 是没解锁）。 */
function achievement(id: string, unlockedAt: string | null, stages = 1): Achievement {
  return {
    id,
    progress: 1,
    stages: Array.from({ length: stages }, (_, i) => ({ goal: i + 1, draws: 1, unlocked_at: i === 0 ? unlockedAt : null })),
  } as Achievement;
}

const ofId = (cards: ReturnType<typeof playCards>, id: string) => cards.find((card) => card.id === id);

describe("玩法页的卡", () => {
  it("好感度和礼物开着时显示礼物、成就、日历和约定，礼物在上面，各去各的子页", () => {
    const cards = playCards(context());

    expect(cards.map((card) => [card.id, card.name, card.href])).toEqual([
      ["gifts", "선물", "/play/gifts"],
      ["achievements", "업적", "/play/achievements"],
      ["calendar", "달력", "/play/calendar"],
      ["promises", "약속", "/play/promises"],
    ]);
  });

  it("没开放时显示日历和约定", () => {
    const cards = playCards(context({ state: giftState({ open: false }) }));

    expect(cards.map((card) => card.id)).toEqual(["calendar", "promises"]);
  });

  it("接口还没回来时卡片就在，状态那一行是空的", () => {
    const cards = playCards(context({ state: null, calendar: null }));

    expect(cards.map((card) => [card.id, card.status])).toEqual([
      ["gifts", ""],
      ["achievements", ""],
      ["calendar", ""],
      ["promises", ""],
    ]);
  });
});

describe("「礼物」卡的状态", () => {
  const status = (state: Partial<GiftState>) => ofId(playCards(context({ state: giftState(state) })), "gifts")?.status;

  it("背包空着、没有重置卡时只写还有几次抽奖", () => {
    expect(status({ draws: 3 })).toBe("뽑기 3회 남음");
    expect(status({ draws: 0 })).toBe("뽑기 0회 남음");
  });

  it("背包里有东西时加件数，不是种数", () => {
    expect(status({ draws: 3, backpack: [{ gift_id: "cake", count: 2 }, { gift_id: "tea", count: 10 }] })).toBe(
      "뽑기 3회 남음 · 가방에 12개",
    );
  });

  it("有重置卡时再加张数，背包空着时不写背包那一段", () => {
    expect(
      status({ draws: 3, backpack: [{ gift_id: "cake", count: 12 }], reset_cards: 1 }),
    ).toBe("뽑기 3회 남음 · 가방에 12개 · 초기화 카드 1장");
    expect(status({ draws: 1, reset_cards: 2 })).toBe("뽑기 1회 남음 · 초기화 카드 2장");
  });
});

describe("「成就」卡的状态", () => {
  const status = (state: Partial<GiftState>, achievementsSeenAt: string | null = null) =>
    ofId(playCards(context({ state: giftState(state), achievementsSeenAt })), "achievements")?.status;

  it("平时写已解锁几个阶段，没解锁的不算", () => {
    const achievements = [achievement("turns", BEFORE, 3), achievement("draws", null), achievement("gifts", BEFORE)];

    expect(status({ achievements }, AFTER)).toBe("업적 2단계 달성");
    expect(status({ achievements: [] })).toBe("업적 0단계 달성");
  });

  it("有新解锁时换成几个新解锁，和带点的行用同一个看过的时刻比", () => {
    const achievements = [achievement("turns", AFTER), achievement("draws", AFTER), achievement("gifts", BEFORE)];

    expect(status({ achievements }, BEFORE)).toBe("새로 달성한 업적 2개");
    expect(status({ achievements }, null)).toBe("새로 달성한 업적 3개");
    expect(status({ achievements }, AFTER)).toBe("업적 3단계 달성");
  });
});

describe("卡片名字旁的点", () => {
  it("「礼物」卡的点随新到的抽奖次数，到账看过以后就没有", () => {
    expect(ofId(playCards(context({ newRewards: true })), "gifts")).toMatchObject({
      hasDot: true,
      dotLabel: "뽑기 횟수가 추가됐어요",
    });
    expect(ofId(playCards(context({ newRewards: false })), "gifts")?.hasDot).toBe(false);
  });

  it("接口还没回来时抽奖次数的点照样跟着，状态那一行是空的", () => {
    expect(ofId(playCards(context({ state: null, newRewards: true })), "gifts")).toMatchObject({
      hasDot: true,
      status: "",
    });
  });

  it("「成就」卡的点随新解锁的成就，看过以后就没有", () => {
    const state = giftState({ achievements: [achievement("turns", AFTER)] });

    expect(ofId(playCards(context({ state, achievementsSeenAt: BEFORE })), "achievements")).toMatchObject({
      hasDot: true,
      dotLabel: "새로 달성한 업적이 있어요",
    });
    expect(ofId(playCards(context({ state, achievementsSeenAt: AFTER })), "achievements")?.hasDot).toBe(false);
  });

  it("新到的抽奖次数不点亮「成就」卡，新解锁的成就也不点亮「礼物」卡", () => {
    const state = giftState({ achievements: [achievement("turns", AFTER)] });
    const cards = playCards(context({ state, newRewards: false, achievementsSeenAt: null }));

    expect(ofId(cards, "gifts")?.hasDot).toBe(false);
    expect(ofId(playCards(context({ newRewards: true })), "achievements")?.hasDot).toBe(false);
  });
});

describe("「日历」卡的状态", () => {
  const status = (change: Partial<CalendarCardContext> = {}) =>
    ofId(playCards(context({ calendar: calendar(change) })), "calendar")?.status;
  const only = (...shown: CalendarKind[]) => ({ shown });

  it("写最近的一件：谁的生日、节假日、我的生日", () => {
    expect(status()).toBe("다음 일정 · 10월 27일 樋口円香의 생일");
    expect(status(only("holiday"))).toBe("다음 일정 · 11월 3일 文化の日");
    expect(status(only("producer"))).toBe("다음 일정 · 11월 3일 내 생일");
  });

  it("今天就有时写今天", () => {
    expect(status({ today: "2026-10-27" })).toBe("오늘 · 樋口円香의 생일");
  });

  it("三类全筛掉时为空", () => {
    expect(status(only())).toBe("");
  });

  it("好感度和礼物的状态还没回来也有", () => {
    expect(ofId(playCards(context({ state: null })), "calendar")?.status).toBe("다음 일정 · 10월 27일 樋口円香의 생일");
  });

  it("本周还有工作待排时写在前面；全排完、没发布或日程关着（都给 0）时只有下一个", () => {
    const pending = (schedulePending: number, change: Partial<CalendarCardContext> = {}) =>
      ofId(playCards(context({ calendar: calendar(change), schedulePending })), "calendar")?.status;

    expect(pending(3)).toBe("이번 주에 배정할 일 3건 · 다음 일정 · 10월 27일 樋口円香의 생일");
    expect(pending(1, only())).toBe("이번 주에 배정할 일 1건");
    expect(pending(0)).toBe("다음 일정 · 10월 27일 樋口円香의 생일");
  });
});

/** 记过的她：下一次推算的经期第一天是 `next`。 */
function recorded(id: string, next: string): Her {
  return {
    character_id: id,
    records: [{ id: `${id}-1`, first_day: "2026-09-01", days: 5 }],
    estimate: {
      cycle: 28,
      period: 5,
      reasons: [],
      periods: [
        { first_day: next, days: 5 },
        { first_day: "2026-12-01", days: 5 },
        { first_day: "2026-12-29", days: 5 },
      ],
      off_by: null,
      today: null,
    },
  };
}

const SHORT: Record<string, string> = { mano: "真乃", madoka: "円香", koito: "小糸" };

function cycles(hers: Her[]): CyclesCardContext {
  return { today: "2026-10-25", hers, nameOf: (id) => SHORT[id] };
}

const unrecorded = (id: string): Her => ({ character_id: id, records: [], estimate: null });

describe("「周期」卡", () => {
  it("周期开着时跟在约定后面，去周期子页", () => {
    const cards = playCards(context({ cycles: cycles([unrecorded("mano")]) }));

    expect(cards.map((card) => [card.id, card.name, card.href])).toEqual([
      ["gifts", "선물", "/play/gifts"],
      ["achievements", "업적", "/play/achievements"],
      ["calendar", "달력", "/play/calendar"],
      ["promises", "약속", "/play/promises"],
      ["cycles", "생리 주기", "/play/cycles"],
    ]);
  });

  it("周期关着、或还没读到时没有这张卡（读到之前不闪出来）", () => {
    expect(ofId(playCards(context({ cycles: null })), "cycles")).toBeUndefined();
  });

  it("好感度和礼物没开放时照样有", () => {
    const cards = playCards(context({ state: giftState({ open: false }), cycles: cycles([]) }));

    expect(cards.map((card) => card.id)).toEqual(["calendar", "promises", "cycles"]);
  });

  const status = (hers: Her[]) => ofId(playCards(context({ cycles: cycles(hers) })), "cycles")?.status;

  it("一位都没记过时写那行说明", () => {
    expect(status([unrecorded("mano"), unrecorded("madoka")])).toBe("아이돌의 말과 행동을 참고해 생리 기간을 기록하면 다음 생리일을 예상할 수 있어요.");
  });

  it("记过时写几位，和推算的下一次不早于今天里最早的那位", () => {
    expect(
      status([recorded("mano", "2026-11-03"), unrecorded("hiori"), recorded("madoka", "2026-10-31"), recorded("koito", "2026-10-24")]),
    ).toBe("3명 기록 · 가장 가까운 예정일은 円香, 10월 31일");
  });

  it("推算的下一次就是今天时算最近", () => {
    expect(status([recorded("mano", "2026-11-03"), recorded("madoka", "2026-10-25")])).toBe("2명 기록 · 가장 가까운 예정일은 円香, 10월 25일");
  });

  it("都过了日子时取推算的下一次最早的那位", () => {
    expect(status([recorded("mano", "2026-10-20"), recorded("madoka", "2026-10-12")])).toBe("2명 기록 · 가장 가까운 예정일은 円香, 10월 12일");
  });
});

describe("「VA-283」卡", () => {
  const bar = (change: Partial<PlayContext>) => ofId(playCards(context(change)), "bar");

  it("酒吧开着时排在最后，去酒吧，没有点", () => {
    const cards = playCards(context({ cycles: cycles([]), bar: { rewardToday: true } }));

    expect(cards.map((card) => card.id)).toEqual(["gifts", "achievements", "calendar", "promises", "cycles", "bar"]);
    expect(ofId(cards, "bar")).toMatchObject({ name: "VA-283", href: "/play/bar", hasDot: false });
  });

  it("酒吧关着、或还没读到时没有这张卡（读到之前不闪出来）", () => {
    expect(bar({ bar: null })).toBeUndefined();
  });

  it("今天第一次光顾还有奖励时这样写", () => {
    expect(bar({ bar: { rewardToday: true } })?.status).toBe("오늘 첫 손님을 맞이하면 보상이 있어요");
  });

  it("好感度和礼物开着、今天玩完过时说奖励领过了", () => {
    expect(bar({ bar: { rewardToday: false } })?.status).toBe("오늘 보상을 받았어요");
  });

  it("好感度和礼物关着时只说这里做什么", () => {
    const shown = bar({ state: giftState({ open: false }), bar: { rewardToday: false } });

    expect(shown?.status).toBe("가게에 온 아이돌에게 한 잔 만들어 주세요");
  });

  it("礼物状态还没读到时状态先空着", () => {
    expect(bar({ state: null, bar: { rewardToday: false } })?.status).toBe("");
  });
});
