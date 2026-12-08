import { describe, expect, it } from "vitest";
import { linkUrl, signInFailure, signInUrl } from "@/lib/signIn";

describe("signInFailure", () => {
  it("says nothing when signing in did not fail", () => {
    expect(signInFailure(null)).toBeNull();
    expect(signInFailure("")).toBeNull();
  });

  it("explains each reason the backend gives", () => {
    expect(signInFailure("too_new")).toContain("1년");
    expect(signInFailure("email_unverified")).toContain("인증");
    expect(signInFailure("banned")).toContain("정지");
    expect(signInFailure("not_invited")).toContain("초대 링크");
    expect(signInFailure("invite_invalid")).toContain("만료");
    expect(signInFailure("taken")).toContain("다른 사용자");
  });

  it("tells a banned user, or one who needs an invite link, how to reach the deployer, when the deployer says how", () => {
    expect(signInFailure("not_invited", "admin@example.com")).toContain("admin@example.com");
    expect(signInFailure("not_invited", null)).toBe(signInFailure("not_invited"));
    expect(signInFailure("too_new", "admin@example.com")).not.toContain("admin@example.com");
  });

  it("still says signing in failed for a reason it does not know", () => {
    expect(signInFailure("something_new")).toBe("로그인하지 못했어요. 다시 시도해 주세요.");
  });
});

describe("signInUrl", () => {
  it("starts at the backend, which sends the browser on to the provider", () => {
    expect(signInUrl("github")).toBe("/api/auth/github/start");
    expect(signInUrl("github", "a-B_9")).toBe("/api/auth/github/start?invite=a-B_9");
    expect(linkUrl("google")).toBe("/api/auth/google/start?link=1");
  });
});
