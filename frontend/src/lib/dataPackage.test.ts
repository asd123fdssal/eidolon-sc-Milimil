import { strToU8, zipSync } from "fflate";
import { describe, expect, it } from "vitest";

import { ApiError } from "@/lib/api";
import {
  FORMAT,
  choose,
  chosenCategories,
  exportHref,
  packageFailure,
  importSummary,
  isDisabled,
  readManifest,
  selectAll,
} from "@/lib/dataPackage";

describe("勾选框", () => {
  it("默认全选给出的几类", () => {
    expect(chosenCategories(selectAll(["conversations", "photos", "memories", "profile"]))).toEqual([
      "conversations",
      "photos",
      "memories",
      "profile",
    ]);
    expect(chosenCategories(selectAll(["profile"]))).toEqual(["profile"]);
  });

  it("不勾对话时照片既不能勾、也算没勾；再勾上对话，照片仍是没勾", () => {
    const all = selectAll(["conversations", "photos", "memories", "profile"]);

    const noConversations = choose(all, "conversations", false);
    expect(isDisabled(noConversations, "photos")).toBe(true);
    expect(chosenCategories(noConversations)).toEqual(["memories", "profile"]);
    expect(chosenCategories(choose(noConversations, "photos", true))).toEqual(["memories", "profile"]);

    const back = choose(noConversations, "conversations", true);
    expect(isDisabled(back, "photos")).toBe(false);
    expect(chosenCategories(back)).toEqual(["conversations", "memories", "profile"]);
  });

  it("导出地址按顺序列出勾了的几类", () => {
    const choice = choose(selectAll(["conversations", "photos", "memories", "profile"]), "memories", false);
    expect(exportHref(chosenCategories(choice))).toBe("/api/account/data-package?include=conversations%2Cphotos%2Cprofile");
  });
});

function zip(entries: Record<string, [string, number]>): Blob {
  const files = Object.fromEntries(
    Object.entries(entries).map(([name, [text, level]]) => [name, [strToU8(text), { level }]]),
  );
  return new Blob([zipSync(files as Parameters<typeof zipSync>[0])]);
}

const MANIFEST = { format: 1, exported_at: "2026-10-19T08:00:00.000000+00:00", categories: ["profile"], counts: { profile: 1 } };

describe("读数据包开头的 manifest.json", () => {
  it("列出包里有、这里能导入的几类", async () => {
    const manifest = { ...MANIFEST, format: FORMAT, categories: ["conversations", "photos", "profile", "cycles", "letters", "albums"] };
    const file = zip({ "manifest.json": [JSON.stringify(manifest), 0], "data.json": ["{}", 6] });

    expect(await readManifest(file)).toEqual({
      kind: "package",
      categories: ["conversations", "photos", "profile", "cycles", "letters"],
    });
  });

  it("格式比这里新时是 too_new", async () => {
    const file = zip({ "manifest.json": [JSON.stringify({ ...MANIFEST, format: FORMAT + 1 }), 0], "data.json": ["{}", 6] });

    expect(await readManifest(file)).toEqual({ kind: "too_new" });
  });

  it("超过 200 MB 时不读，直接是太大", async () => {
    const file = zip({ "manifest.json": [JSON.stringify(MANIFEST), 0], "data.json": ["{}", 6] });
    const large = { size: 200 * 1024 * 1024 + 1, slice: () => file.slice(), stream: () => file.stream() } as Blob;

    expect(await readManifest(large)).toEqual({ kind: "too_large" });
  });

  it("读不出来就是坏包", async () => {
    const cases: Record<string, Blob> = {
      "不是 zip": new Blob(["not a zip at all"]),
      "第一个条目不是 manifest.json": zip({ "data.json": ["{}", 6], "manifest.json": [JSON.stringify(MANIFEST), 0] }),
      "不是 JSON": zip({ "manifest.json": ["{", 0] }),
      "没有格式号": zip({ "manifest.json": [JSON.stringify({ categories: ["profile"] }), 0] }),
      "类别不是列表": zip({ "manifest.json": [JSON.stringify({ ...MANIFEST, categories: "profile" }), 0] }),
    };
    for (const [name, file] of Object.entries(cases)) {
      expect(await readManifest(file), name).toEqual({ kind: "broken" });
    }
  });
});

describe("导入结果的一句话", () => {
  const nothing = { conversations: 0, photos: 0, memories: 0, profile: false, skipped: [], cycles: 0, cycles_skipped: 0, letters: 0, letters_skipped: 0 };

  it("说导入了什么", () => {
    expect(importSummary({ ...nothing, profile: true })).toBe("프로듀서 프로필을 가져왔어요.");
    expect(importSummary({ ...nothing, conversations: 3, photos: 2, memories: 12, profile: true })).toBe(
      "가져온 항목: 대화 3건, 사진 2장, 기억 12개, 프로듀서 프로필",
    );
    expect(importSummary({ ...nothing, memories: 1 })).toBe("가져온 항목: 기억 1개");
    expect(importSummary({ ...nothing, memories: 1, cycles: 5, profile: true })).toBe(
      "가져온 항목: 기억 1개, 생리 주기 기록 5건, 프로듀서 프로필",
    );
    expect(importSummary({ ...nothing, conversations: 1, letters: 2 })).toBe("가져온 항목: 대화 1건, 편지 2통");
  });

  it("什么也没新加时照实说", () => {
    expect(importSummary(nothing)).toBe("새로 가져올 내용이 없어요.");
  });

  it("带上跳过的角色", () => {
    expect(
      importSummary({
        ...nothing,
        conversations: 1,
        skipped: [
          { character_name: "月岡恋鐘", conversations: 2 },
          { character_name: "櫻木真乃", conversations: 1 },
        ],
      }),
    ).toBe("가져온 항목: 대화 1건 이 서버에 해당 아이돌들이 없어 일부 대화를 건너뛰었어요. 건너뛴 대화: 月岡恋鐘의 대화 2건, 櫻木真乃의 대화 1건");
    expect(importSummary({ ...nothing, skipped: [{ character_name: "月岡恋鐘", conversations: 2 }] })).toBe(
      "새로 가져올 내용이 없어요. 이 서버에 해당 아이돌이 없어 일부 대화를 건너뛰었어요. 건너뛴 대화: 月岡恋鐘의 대화 2건",
    );
  });

  it("带上跳过的周期记录", () => {
    expect(importSummary({ ...nothing, cycles: 3, cycles_skipped: 2 })).toBe("가져온 항목: 생리 주기 기록 3건 생리 주기 기록 2건을 건너뛰었어요.");
    expect(importSummary({ ...nothing, letters: 1, letters_skipped: 2 })).toBe("가져온 항목: 편지 1통 편지 2통을 건너뛰었어요.");
    expect(
      importSummary({ ...nothing, skipped: [{ character_name: "月岡恋鐘", conversations: 2 }], cycles_skipped: 1 }),
    ).toBe("새로 가져올 내용이 없어요. 이 서버에 해당 아이돌이 없어 일부 대화를 건너뛰었어요. 건너뛴 대화: 月岡恋鐘의 대화 2건 생리 주기 기록 1건을 건너뛰었어요.");
  });
});

describe("导入、导出被拒时的提示", () => {
  it("按错误码给一句", () => {
    expect(packageFailure(new ApiError("x", 409, { code: "busy" })).message).toBe("다른 데이터 패키지를 가져오거나 내보내는 중이에요.");
    expect(packageFailure(new ApiError("x", 422, { code: "broken" })).message).toBe("사용할 수 없는 데이터 패키지예요.");
    expect(packageFailure(new ApiError("x", 422, { code: "too_new" })).message).toBe(
      "더 최신 버전에서 만든 데이터 패키지예요. 서버 운영자가 업데이트한 뒤 다시 가져오세요.",
    );
  });

  it("反向代理挡下的太大没有错误码，也提示不带照片重新导出", () => {
    expect(packageFailure(new ApiError("请求失败（413）", 413)).message).toBe(
      "데이터 패키지가 200MB를 넘어요. 사진을 제외하고 다시 내보내세요.",
    );
  });

  it("今天的次数用完时说几点以后能再导，按这台设备的时区；不指去自带密钥，自带密钥绕不过导入的次数", () => {
    const usedUp = new ApiError("x", 429, { code: "used_up", retryAt: "2026-10-19T16:00:00+00:00" });

    expect(packageFailure(usedUp, "Asia/Shanghai").message).toBe("오늘 가져올 수 있는 횟수를 모두 사용했어요. 00:00 이후에 다시 가져올 수 있어요.");
    expect(packageFailure(usedUp, "Asia/Tokyo").message).toBe("오늘 가져올 수 있는 횟수를 모두 사용했어요. 01:00 이후에 다시 가져올 수 있어요.");
    expect(packageFailure(usedUp).toOwnKeys).toBeFalsy();
  });

  it("没有错误码时照后端说的；没登录时带上去登录的链接", () => {
    const signedOut = packageFailure(new ApiError("请先登录", 401));

    expect(signedOut.message).toBe("请先登录");
    expect(signedOut.signedOut).toBe(true);
    expect(packageFailure(new TypeError("Failed to fetch")).message).toBe("Failed to fetch");
  });
});
