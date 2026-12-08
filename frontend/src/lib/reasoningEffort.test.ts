import { describe, expect, it } from "vitest";
import { EFFORT_UNSET, effortChoices, effortHintText, effortOptions, type EffortHint } from "@/lib/reasoningEffort";

const deepseek: EffortHint = {
  provider: "deepseek",
  model: "deepseek-v4-pro",
  thinks: true,
  efforts: ["low", "high", "max"],
  turns_off: "by_switch",
};

describe("effortOptions", () => {
  it("lists every choice as it does without a hint, none of them noted", () => {
    for (const protocol of ["chat-completions", "anthropic"]) {
      const options = effortOptions(protocol, null);
      expect(options.map((o) => o.value)).toEqual(effortChoices(protocol));
      expect(options.filter((o) => o.unlisted)).toEqual([]);
    }
    expect(effortOptions("chat-completions", null)[0]).toEqual({ value: EFFORT_UNSET, label: "설정 안 함", unlisted: false });
  });

  it("notes the efforts the catalog does not list, leaving every one to choose", () => {
    const options = effortOptions("chat-completions", deepseek);

    expect(options.map((o) => o.value)).toEqual(effortChoices("chat-completions"));
    expect(options.filter((o) => o.unlisted).map((o) => o.value)).toEqual(["none", "minimal", "medium", "xhigh"]);
    expect(options.find((o) => o.value === "medium")?.label).toBe("중간 (medium)");
  });

  it("notes none only where the catalog does not say it turns off by that effort", () => {
    const off = (turns_off: EffortHint["turns_off"]) =>
      effortOptions("anthropic", { ...deepseek, turns_off }).find((o) => o.value === "none")?.unlisted;

    expect([off("by_effort"), off("by_switch")]).toEqual([false, true]);
  });

  it("notes every effort of a model that does not think", () => {
    const options = effortOptions("chat-completions", { ...deepseek, thinks: false, efforts: [], turns_off: null });

    expect(options.filter((o) => !o.unlisted).map((o) => o.value)).toEqual([EFFORT_UNSET]);
  });
});

describe("effortHintText", () => {
  it("says nothing without a hint", () => {
    expect(effortHintText(null)).toBeNull();
  });

  it("names the catalog's entry, the efforts it lists and how it turns off", () => {
    expect(effortHintText(deepseek)).toBe(
      "models.dev의 deepseek 모델 정보 · deepseek-v4-pro 지원하는 추론 강도: 낮음, 높음, 최대 이 모델에는 별도의 추론 스위치가 있어요. ‘끄기’가 적용되지 않으면 추가 요청 매개변수로 추론을 끄세요. 참고용 정보예요. 설정은 그대로 저장할 수 있어요.",
    );
    expect(effortHintText({ ...deepseek, efforts: ["low", "medium", "high"], turns_off: "by_effort" })).toBe(
      "models.dev의 deepseek 모델 정보 · deepseek-v4-pro 지원하는 추론 강도: 낮음, 중간, 높음 추론을 끌 수 있어요. 참고용 정보예요. 설정은 그대로 저장할 수 있어요.",
    );
    expect(effortHintText({ ...deepseek, efforts: [], turns_off: null })).toBe(
      "models.dev의 deepseek 모델 정보 · deepseek-v4-pro 추론 강도를 단계별로 조절할 수 없어요. 추론을 끌 수 없어요. 참고용 정보예요. 설정은 그대로 저장할 수 있어요.",
    );
    expect(effortHintText({ ...deepseek, thinks: false, efforts: [], turns_off: null })).toBe(
      "models.dev의 deepseek 모델 정보 · deepseek-v4-pro 추론 기능이 없는 모델이에요. 참고용 정보예요. 설정은 그대로 저장할 수 있어요.",
    );
  });
});
