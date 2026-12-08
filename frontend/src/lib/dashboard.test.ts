import { describe, expect, it } from "vitest";

import {
  achievementTiles,
  barTiles,
  affinityRows,
  countTicks,
  durationRange,
  formatCount,
  formatCacheHitRate,
  formatDuration,
  formatFetchedAt,
  formatMs,
  formatPercentiles,
  formatShare,
  formatUsage,
  foldedCount,
  healthRowId,
  healthRowName,
  healthStatus,
  healthSummary,
  isDashboardRange,
  axisLabels,
  dashboardHref,
  dashboardTabs,
  labelledStretches,
  letterTiles,
  momentTiles,
  rangeFromQuery,
  reachOutTiles,
  scheduleTiles,
  cycleTiles,
  splitZeroRows,
  stretchLabel,
  stretchSpan,
  strippedText,
  tabFromQuery,
} from "@/lib/dashboard";

/** An ISO time at a local hour, as the backend sends a stretch's start. */
const local = (month: number, day: number, hour: number) =>
  new Date(2026, month - 1, day, hour).toISOString();

describe("isDashboardRange", () => {
  it("knows only the ranges the backend serves", () => {
    for (const [value, known] of [["24h", true], ["1y", false]] as const)
      expect(isDashboardRange(value), value).toBe(known);
  });
});

describe("rangeFromQuery, tabFromQuery and dashboardHref", () => {
  it("takes a served range from the address and falls back to 24 hours", () => {
    expect(rangeFromQuery("7d")).toBe("7d");
    for (const value of [undefined, "1y", ["7d", "30d"]]) expect(rangeFromQuery(value), String(value)).toBe("24h");
  });

  it("takes a tab from the address and falls back to the overview", () => {
    expect(tabFromQuery("cost")).toBe("cost");
    for (const value of [undefined, "health", ["usage", "cost"]]) expect(tabFromQuery(value), String(value)).toBe("overview");
  });

  it("leaves the default range and tab out of the address", () => {
    expect(dashboardHref("/admin", "24h", "overview")).toBe("/admin");
    expect(dashboardHref("/admin", "90d", "overview")).toBe("/admin?range=90d");
    expect(dashboardHref("/admin", "24h", "usage")).toBe("/admin?tab=usage");
    expect(dashboardHref("/admin", "7d", "cost")).toBe("/admin?range=7d&tab=cost");
  });
});

describe("formatFetchedAt", () => {
  it("gives the clock today and the day as well on another day", () => {
    const now = new Date(2026, 9, 8, 16, 30);
    expect(formatFetchedAt(new Date(2026, 9, 8, 9, 5), now)).toBe("09:05");
    expect(formatFetchedAt(new Date(2026, 9, 7, 23, 59), now)).toBe("10월 7일 23:59");
  });
});

describe("number formats", () => {
  it("counts are comma'd, in 万 from ten thousand on, and in 亿 from a hundred million on", () => {
    const cases: [number, string][] = [
      [0, "0"],
      [1284, "1,284"],
      [12_900, "1.3만"],
      [40_000, "4만"],
      [99_940_000, "9994만"],
      [99_999_600, "1억"],
      [122_380_000, "1.22억"],
      [149_063_000, "1.49억"],
      [210_000_000, "2.1억"],
      [300_000_000, "3억"],
    ];
    for (const [n, shown] of cases) expect(formatCount(n), String(n)).toBe(shown);
  });

  it("shares are to one decimal, a sliver is never 0, and of nothing there is none", () => {
    const cases: [number, number, string][] = [
      [1, 4, "25%"], [1, 3, "33.3%"], [0, 5, "0%"], [1, 5000, "<0.1%"], [0, 0, "—"],
    ];
    for (const [part, whole, shown] of cases) expect(formatShare(part, whole), `${part}/${whole}`).toBe(shown);
  });

  it("durations are in ms under a second, then in seconds", () => {
    const cases: [number | null, string][] = [[null, "—"], [842.4, "842 ms"], [1250, "1.3 s"], [3000, "3 s"]];
    for (const [ms, shown] of cases) expect(formatMs(ms), String(ms)).toBe(shown);
  });
});

describe("healthStatus", () => {
  it("goes by the error rate, and says nothing without calls", () => {
    const cases: [number, number, ReturnType<typeof healthStatus>][] = [
      [0, 0, "idle"], [100, 0.01, "ok"], [100, 0.05, "degraded"], [100, 0.5, "failing"],
    ];
    for (const [calls, rate, status] of cases)
      expect(healthStatus({ calls, error_rate: rate }), `${calls} ${rate}`).toBe(status);
  });
});

describe("healthSummary", () => {
  const row = (service: string, calls: number, error_rate: number) =>
    ({ service, own_key: false, calls, error_rate, errors_by_kind: {}, latency_ms: { p50: null, p95: null }, usage: [], usage_unknown: 0 }) as unknown as Parameters<typeof healthSummary>[0][number];

  it("is idle without calls, ok when every called service is fine", () => {
    expect(healthSummary([]).kind).toBe("idle");
    expect(healthSummary([row("tts", 0, 0)]).kind).toBe("idle");
    expect(healthSummary([row("tts", 100, 0.01), row("stt", 0, 0)]).kind).toBe("ok");
  });

  it("lists the troubled services, failing first, then by error rate", () => {
    const summary = healthSummary([
      row("tts", 100, 0.05), row("stt", 100, 0.5), row("rerank", 100, 0.08), row("judge", 100, 0),
    ]);
    expect(summary.kind).toBe("problems");
    if (summary.kind !== "problems") return;
    expect(summary.worst).toBe("failing");
    expect(summary.rows.map((r) => r.service)).toEqual(["stt", "rerank", "tts"]);
  });
});

describe("the health table's rows", () => {
  type Row = Parameters<typeof healthRowId>[0];
  const base = { own_key: false, calls: 3, errors: 0, error_rate: 0, errors_by_kind: {}, latency_ms: { p50: 900, p95: 1500 }, usage: [], usage_unknown: 0 };
  const llm = (own_key = false): Row =>
    ({ ...base, service: "chat_llm", own_key, first_token_ms: { p50: 842.4, p95: 1250 } }) as Row;
  const tts = { ...base, service: "tts" } as Row;

  it("are one for each service on the deployer's keys and one on users' own", () => {
    const rows = [llm(), llm(true), tts];
    expect(new Set(rows.map(healthRowId)).size).toBe(rows.length);
  });

  it("say how soon an LLM's first word came, and nothing of it for other services", () => {
    expect(formatPercentiles(llm().first_token_ms)).toBe("842 ms / 1.3 s");
    expect(formatPercentiles(tts.first_token_ms)).toBe("—");
  });

  it("say how much of an LLM's input hit the cache, and nothing of it for other services", () => {
    expect(formatCacheHitRate({ ...llm(), cache_hit_rate: 0.7234 })).toBe("72.3%");
    expect(formatCacheHitRate({ ...llm(), cache_hit_rate: 0 })).toBe("0%");
    expect(formatCacheHitRate({ ...llm(), cache_hit_rate: null })).toBe("—");
    expect(formatCacheHitRate(tts)).toBe("—");
  });

  it("are named by service and whose keys", () => {
    expect(healthRowName(tts)).toBe("음성 합성");
    expect(healthRowName(llm())).toBe("아이돌 대화 모델(LLM)");
    expect(healthRowName(llm(true))).toBe("아이돌 대화 모델(LLM) (개인 API 키)");
  });

  it("say from how many photos tags were stripped, by part of the line, for image generation alone", () => {
    const image = { ...base, service: "image" } as Row;
    expect(strippedText({ ...image, stripped_photos: 2, stripped: { nudity: 2, appearance: 1 } })).toBe(
      "사진 2장에서 제거된 태그: 노출 2, 외모 1",
    );
    expect(strippedText({ ...image, stripped_photos: 0, stripped: {} })).toBeNull();
    expect(strippedText(tts)).toBeNull();
  });
});

describe("splitZeroRows", () => {
  it("keeps the counted rows in order and sets the zeros apart", () => {
    const { counted, zero } = splitZeroRows([
      { id: "a", count: 3 }, { id: "b", count: 0 }, { id: "c", count: 1 }, { id: "d", count: 0 },
    ]);
    expect(counted.map((r) => r.id)).toEqual(["a", "c"]);
    expect(zero.map((r) => r.id)).toEqual(["b", "d"]);
  });
});

describe("formatUsage", () => {
  it("shows input and output where billed apart, input alone otherwise, and the calls that did not say", () => {
    expect(formatUsage([{ unit: "tokens", input: 12_345, output: 678, cached: 9000 }], 0)).toBe(
      "입력 1.2만 · 출력 678 토큰",
    );
    expect(formatUsage([{ unit: "tokens", input: 300, output: null }], 2)).toBe("300 토큰 · 사용량 미상 2건");
    expect(formatUsage([], 0)).toBe("—");
    // 单位译成中文，和花费表一致，不再是后端的 bytes、seconds。
    expect(formatUsage([{ unit: "bytes", input: 770, output: null }], 0)).toBe("770 바이트");
    expect(formatUsage([{ unit: "seconds", input: 89, output: null }], 0)).toBe("89 초");
  });
});

describe("stretches of the trend", () => {
  it("are labelled by hour, by day, or by day at midnight for six-hour stretches", () => {
    expect(stretchLabel(local(10, 7, 14), "hour")).toBe("14:00");
    expect(stretchLabel(local(10, 7, 6), "6h")).toBe("06:00");
    expect(stretchLabel(local(10, 7, 0), "6h")).toBe("10월 7일");
    expect(stretchLabel(local(10, 7, 0), "day")).toBe("10월 7일");
  });

  it("span their whole length in the tooltip", () => {
    expect(stretchSpan(local(10, 7, 14), "hour")).toBe("10월 7일 14:00–15:00");
    expect(stretchSpan(local(10, 7, 18), "6h")).toBe("10월 7일 18:00–00:00");
    expect(stretchSpan(local(10, 7, 0), "day")).toBe("10월 7일");
  });

  it("label six-hour stretches by day where the day changes, so a week never reads 12:00 throughout", () => {
    // 28 six-hour stretches starting at 02:00 local, as UTC-aligned stretches do at UTC+8.
    const starts = Array.from({ length: 28 }, (_, i) => local(10, 1, 2 + i * 6));
    const every4 = axisLabels(starts, "6h", labelledStretches(28, 7));
    expect([...every4.values()]).toEqual(["10월 1일", "10월 2일", "10월 3일", "10월 4일", "10월 5일", "10월 6일", "10월 7일"]);
    const every2 = axisLabels(starts, "6h", labelledStretches(28, 14));
    expect([...every2.values()].slice(0, 3)).toEqual(["10월 1일", "20:00", "10월 2일"]);
    expect(axisLabels(starts, "hour", new Set([0])).get(0)).toBe("02:00");
  });

  it("label at most so many, always the latest", () => {
    expect([...labelledStretches(24, 6)].sort((a, b) => a - b)).toEqual([3, 7, 11, 15, 19, 23]);
    expect(labelledStretches(4, 6).size).toBe(4);
  });
});

describe("countTicks", () => {
  it("are whole, clean steps from 0 past the largest count", () => {
    const cases: [number, number[]][] = [
      [0, [0, 1]],
      [3, [0, 1, 2, 3]],
      [37, [0, 10, 20, 30, 40]],
      [1200, [0, 500, 1000, 1500]],
    ];
    for (const [max, ticks] of cases) expect(countTicks(max), String(max)).toEqual(ticks);
  });
});

describe("call durations", () => {
  it("a duration is in seconds under a minute, then minutes, then hours", () => {
    const cases: [number | null, string][] = [
      [null, "—"],
      [0.4, "0초"],
      [45, "45초"],
      [125, "2분 5초"],
      [600, "10분"],
      [3725, "1시간 2분"],
    ];
    for (const [seconds, shown] of cases) expect(formatDuration(seconds), String(seconds)).toBe(shown);
  });

  it("each stretch of the distribution is named by its bounds", () => {
    const cases: [number, number | null, string][] = [
      [0, 60, "1분 이내"],
      [60, 180, "1–3분"],
      [1800, null, "30분 이상"],
    ];
    for (const [from, to, shown] of cases) expect(durationRange(from, to), `${from}-${to}`).toBe(shown);
  });
});

describe("affinityRows", () => {
  const row = (id: string, judged: number, raised_share: number | null, lowered_share: number | null) => ({
    character_id: id,
    name: id,
    judged,
    raised_share,
    lowered_share,
    cooldowns: 2,
    she_ended: 3,
  });

  it("tells the shares raised and lowered as percentages, dashes for too few, and on a phone ends the row on them", () => {
    const [many, few, none] = affinityRows([
      row("mano", 1200, 0.4, 0.125),
      row("meguru", 3, null, null),
      row("rinze", 20, 0, 0),
    ]);
    expect([many.raised, many.lowered]).toEqual(["40%", "12.5%"]);
    expect([few.raised, few.lowered]).toEqual(["—", "—"]);
    expect([none.raised, none.lowered]).toEqual(["0%", "0%"]);
    expect(many.judged).toBe("1,200");
    // On a phone, each row ends on the two shares, the rest beneath.
    expect(many.end).toBe("상승 40% · 하락 12.5%");
    expect(few.end).toBe("상승 — · 하락 —");
    expect(many.details).toBe("판정한 대화 1,200턴 · 쿨다운 2회 · 통화 또는 대화 종료 3회");
  });
});

describe("letterTiles", () => {
  it("are none where the section is empty", () => {
    expect(letterTiles(null)).toEqual([]);
  });

  it("count the letters written and the times writing one failed", () => {
    expect(letterTiles({ succeeded: 1200, failed: 3 }).map((tile) => [tile.label, tile.value])).toEqual([
      ["작성 완료", "1,200"],
      ["실패", "3"],
    ]);
  });
});

describe("reachOutTiles", () => {
  it("are none where the section is empty", () => {
    expect(reachOutTiles(null)).toEqual([]);
  });

  it("count those reached out and failed, and tell the share answered, a dash of none reached out", () => {
    expect(reachOutTiles({ succeeded: 1200, failed: 3, answered_share: 0.25 }).map((tile) => [tile.label, tile.value])).toEqual([
      ["성공", "1,200"],
      ["실패", "3"],
      ["답장을 받은 비율", "25%"],
    ]);
    expect(reachOutTiles({ succeeded: 0, failed: 2, answered_share: null })[2].value).toBe("—");
  });
});

describe("momentTiles", () => {
  it("are none where the section is empty", () => {
    expect(momentTiles(null)).toEqual([]);
  });

  it("count the moments posted and failed, the replies and failed, and tell the share liked or commented on, a dash of none", () => {
    const section = { posted: 1200, posts_failed: 3, replied: 40, replies_failed: 2, liked_or_commented_share: 0.25 };
    expect(momentTiles(section).map((tile) => [tile.label, tile.value])).toEqual([
      ["게시 성공", "1,200"],
      ["게시 실패", "3"],
      ["댓글 답글 작성", "40"],
      ["답글 작성 실패", "2"],
      ["최근 30일간 프로듀서가 좋아요나 댓글을 남긴 게시물 비율", "25%"],
    ]);
    expect(momentTiles({ ...section, liked_or_commented_share: null })[4].value).toBe("—");
  });
});

describe("barTiles", () => {
  it("are none where the section is empty", () => {
    expect(barTiles(null)).toEqual([]);
  });

  it("count the visits begun, done and failed", () => {
    expect(barTiles({ visits: 1200, done: 800, failed: 3 }).map((tile) => [tile.label, tile.value])).toEqual([
      ["방문", "1,200"],
      ["플레이 완료", "800"],
      ["실패", "3"],
    ]);
  });
});

describe("scheduleTiles", () => {
  it("are none where schedules are off", () => {
    expect(scheduleTiles(null)).toEqual([]);
  });

  it("count the users who saved a schedule this week", () => {
    expect(scheduleTiles(1234).map((tile) => [tile.label, tile.value])).toEqual([["이번 주 일정이 있는 사용자 수", "1,234"]]);
  });
});

describe("cycleTiles", () => {
  it("are none where cycles are off", () => {
    expect(cycleTiles(null)).toEqual([]);
  });

  it("count the users who wrote down any period", () => {
    expect(cycleTiles(1234).map((tile) => [tile.label, tile.value])).toEqual([["주기를 기록한 사용자 수", "1,234"]]);
  });
});

describe("foldedCount", () => {
  it("shows the first five of a long list, and all of a list that would hide just one", () => {
    expect([6, 7].map(foldedCount)).toEqual([6, 5]);
  });
});

describe("achievementTiles", () => {
  it("are none where the section is empty", () => {
    expect(achievementTiles(null)).toEqual([]);
  });

  it("count the stages unlocked, the draws they gave and the reset cards", () => {
    expect(achievementTiles({ stages: 1200, draws: 3400, reset_cards: 0 }).map((tile) => [tile.label, tile.value])).toEqual([
      ["달성한 업적 단계 수", "1,200"],
      ["지급한 뽑기 기회", "3,400"],
      ["초기화 카드", "0"],
    ]);
  });
});

describe("dashboardTabs", () => {
  const affinity = { cooldowns: 0, cooled_users: 0, out_of_line: 0, manipulation: 0, levels: [0, 0, 0, 0, 0], characters: [] };
  const achievements = { stages: 0, draws: 0, reset_cards: 0 };
  const WITH = ["overview", "usage", "affinity", "cost"];

  it("have「好感度」where affinity is on, or achievements were unlocked in the range while it was", () => {
    expect(dashboardTabs({ affinity, achievements, scheduled_this_week: null, recorded_cycles: null })).toEqual(WITH);
    expect(dashboardTabs({ affinity: null, achievements, scheduled_this_week: null, recorded_cycles: null })).toEqual(WITH);
  });

  it("have「好感度」where affinity is off and schedules are on, for their tile", () => {
    expect(dashboardTabs({ affinity: null, achievements: null, scheduled_this_week: 0, recorded_cycles: null })).toEqual(WITH);
  });

  it("have「好感度」where affinity is off and cycles are on, for their tile", () => {
    expect(dashboardTabs({ affinity: null, achievements: null, scheduled_this_week: null, recorded_cycles: 0 })).toEqual(WITH);
  });

  it("have none where all are empty", () => {
    expect(dashboardTabs({ affinity: null, achievements: null, scheduled_this_week: null, recorded_cycles: null })).toEqual([
      "overview",
      "usage",
      "cost",
    ]);
  });
});
