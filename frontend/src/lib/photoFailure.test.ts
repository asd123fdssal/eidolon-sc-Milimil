import { describe, expect, it } from "vitest";
import { photoFailureNote, photosUsedUpText } from "@/lib/photoFailure";

describe("photoFailureNote", () => {
  it("says why, with no link", () => {
    expect(photoFailureNote("timeout")).toEqual({ reason: "사진 생성 시간이 초과됐어요", toOwnKeys: false });
  });

  it("sends the user to their own keys where their image key failed", () => {
    expect(photoFailureNote("own_key_failed")).toEqual({ reason: "이미지 생성용 개인 API 키로 요청하지 못했어요", toOwnKeys: true });
  });

  // `toString` is on every object's prototype: a reason is looked up among the reasons' own keys only.
  it.each([null, "toString"])("says the service failed for a reason it does not know: %s", (reason) => {
    expect(photoFailureNote(reason)).toEqual({ reason: "이미지 생성 서비스에 문제가 생겼어요", toOwnKeys: false });
  });
});

describe("photosUsedUpText", () => {
  it("says from when the user may ask again, as the clock in their time zone reads", () => {
    expect(photosUsedUpText("2026-09-28T01:05:00Z", "Asia/Shanghai")).toBe("이번 시간에 받을 수 있는 사진을 모두 받았어요. 09:05 이후에 다시 요청할 수 있어요.");
  });
});
