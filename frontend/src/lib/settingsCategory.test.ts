import { describe, expect, it } from "vitest";

import type { Draft } from "@/lib/producerProfile";
import {
  settingsCategory,
  settingsGroups,
  settingsHref,
  settingsRedirect,
  settingsSummaries,
  shownCategory,
  type SettingsValues,
} from "@/lib/settingsCategory";

describe("路径和类别互转", () => {
  it("一类的路径读回来还是这一类", () => {
    expect(settingsHref("own-keys")).toBe("/settings/own-keys");
    expect(settingsCategory(settingsHref("own-keys"))).toBe("own-keys");
  });

  it.each(["/settings", "/settings/xxx"])("%s 不是哪一类的二级页面", (path) => {
    expect(settingsCategory(path)).toBeNull();
  });

  it("只打开 /settings 时右栏显示档案，二级页面显示它自己那一类", () => {
    expect(shownCategory("/settings")).toBe("profile");
    expect(shownCategory("/settings/call")).toBe("call");
  });
});

describe("一级列表有哪几类", () => {
  it("먼저 말 걸기, 피드, 그룹 채팅, 생리 주기를 순서대로 표시한다", () => {
    expect(settingsGroups({ reachOuts: false, moments: false, cycles: false })[1]).toEqual([
      "call",
      "reach-outs",
      "moments",
      "groups",
      "cycles",
      "appearance",
      "own-keys",
    ]);
  });

  it("账号里没有搭话、朋友圈、周期（部署者没开）时没有这几类，别的照旧", () => {
    expect(settingsGroups({ reachOuts: null, moments: null, cycles: null })).toEqual([
      ["profile", "memories", "stats"],
      ["call", "groups", "appearance", "own-keys"],
      ["sign-in", "data-package"],
      ["about"],
    ]);
  });

  it("各看各的：只开周期时有周期、没有搭话和朋友圈", () => {
    expect(settingsGroups({ reachOuts: null, moments: null, cycles: true })[1]).toEqual([
      "call",
      "groups",
      "cycles",
      "appearance",
      "own-keys",
    ]);
  });

  it("只开朋友圈时有朋友圈，用户自己关了也还在", () => {
    expect(settingsGroups({ reachOuts: null, moments: false, cycles: null })[1]).toEqual([
      "call",
      "moments",
      "groups",
      "appearance",
      "own-keys",
    ]);
  });
});

describe("旧地址和不认识的地址换成哪个路径", () => {
  it.each([
    ["/settings?tab=own-keys", "/settings/own-keys"],
    ["/memories", "/settings/memories"],
  ])("旧地址 %s 换成 %s", (from, to) => {
    expect(settingsRedirect(from)).toBe(to);
  });

  it("换的时候留着地址里别的参数", () => {
    expect(settingsRedirect("/settings?tab=sign-in&linked=google")).toBe("/settings/sign-in?linked=google");
  });

  it.each(["/settings?tab=xxx", "/settings/xxx"])("不认识的 %s 回到 /settings", (from) => {
    expect(settingsRedirect(from)).toBe("/settings");
  });

  it.each(["/settings", "/settings/own-keys"])("%s 不用换", (href) => {
    expect(settingsRedirect(href)).toBeNull();
  });
});

describe("一级列表上的摘要", () => {
  const blank: Draft = {
    formOfAddress: "",
    gender: "",
    timezone: "",
    birthMonth: null,
    birthDay: null,
    city: null,
    findsCities: false,
  };
  const loading: SettingsValues = {
    profile: null,
    detectedTimezone: "Asia/Shanghai",
    memoryCount: null,
    daysKnown: null,
    call: null,
    appearance: null,
    reachOuts: null,
    moments: null,
    cycles: null,
    ownServices: null,
    signInMethods: null,
  };

  it("계정 설정을 읽기 전에도 그룹 채팅에는 고정 설명을 표시한다", () => {
    expect(settingsSummaries(loading)).toEqual({ groups: "일시 중지하면 새 화제가 올라오지 않아요" });
  });

  it("档案是称呼 · 时区；没填称呼、时区自动时照实说", () => {
    const filled = { ...blank, formOfAddress: "小林さん", timezone: "Asia/Tokyo" };
    expect(settingsSummaries({ ...loading, profile: { saved: filled, draft: filled } }).profile).toBe(
      "小林さん · Asia/Tokyo",
    );
    expect(settingsSummaries({ ...loading, profile: { saved: blank, draft: blank } }).profile).toBe(
      "아이돌마다 평소 쓰는 호칭 · 자동 (Asia/Shanghai)",
    );
  });

  it("档案改了没保存时整句换成「有修改未保存」", () => {
    const draft = { ...blank, formOfAddress: "小林さん" };
    expect(settingsSummaries({ ...loading, profile: { saved: blank, draft } }).profile).toBe("저장하지 않은 변경 사항이 있어요");
  });

  it("记忆是条数，一条都没有时「还没有记忆」", () => {
    expect(settingsSummaries({ ...loading, memoryCount: 3 }).memories).toBe("기억 3개");
    expect(settingsSummaries({ ...loading, memoryCount: 0 }).memories).toBe("아직 기억이 없어요");
  });

  it("统计是认识了几天", () => {
    expect(settingsSummaries({ ...loading, daysKnown: 12 }).stats).toBe("처음 만난 지 12일");
  });

  it("通话是通话音质 · 电话质感开／关", () => {
    const call = { micId: "", quality: "high", muted: false, phoneTexture: true } as const;
    expect(settingsSummaries({ ...loading, call }).call).toBe("고음질 · 수화기 음향 효과 켜짐");
    expect(settingsSummaries({ ...loading, call: { ...call, phoneTexture: false } }).call).toBe("고음질 · 수화기 음향 효과 꺼짐");
  });

  it("外观是 SCSP 头像开／关", () => {
    expect(settingsSummaries({ ...loading, appearance: { scspAvatars: true } }).appearance).toBe("SCSP 프로필 이미지 켜짐");
    expect(settingsSummaries({ ...loading, appearance: { scspAvatars: false } }).appearance).toBe("SCSP 프로필 이미지 꺼짐");
  });

  it("搭话是开／关", () => {
    expect(settingsSummaries({ ...loading, reachOuts: true })["reach-outs"]).toBe("켜짐");
    expect(settingsSummaries({ ...loading, reachOuts: false })["reach-outs"]).toBe("꺼짐");
  });

  it("朋友圈是开／关", () => {
    expect(settingsSummaries({ ...loading, moments: true }).moments).toBe("켜짐");
    expect(settingsSummaries({ ...loading, moments: false }).moments).toBe("꺼짐");
  });

  it("周期是开／关", () => {
    expect(settingsSummaries({ ...loading, cycles: true }).cycles).toBe("켜짐");
    expect(settingsSummaries({ ...loading, cycles: false }).cycles).toBe("꺼짐");
  });

  it("自带密钥按 LLM、语音合成、语音识别的顺序列出填了的，一项都没填时「全部用部署者的服务」", () => {
    expect(settingsSummaries({ ...loading, ownServices: ["stt", "llm"] })["own-keys"]).toBe("개인 키 사용 · LLM, 음성 인식");
    expect(settingsSummaries({ ...loading, ownServices: [] })["own-keys"]).toBe("모든 서비스에 서버 운영자의 키 사용");
  });

  it("登录与数据是已绑定的登录方式，用「、」连", () => {
    expect(settingsSummaries({ ...loading, signInMethods: ["github", "google"] })["sign-in"]).toBe("GitHub, Google");
  });
});
