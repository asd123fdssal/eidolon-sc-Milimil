import { describe, expect, it } from "vitest";

import { copy } from "@/i18n";
import { exemptionNote, sayServices, serviceList } from "@/lib/exemptingKeys";

describe("serviceList", () => {
  it.each([
    [["llm"], "LLM"],
    [["llm", "stt"], "LLM 및 음성 인식"],
    [["tts", "stt"], "음성 합성 및 음성 인식"],
    [["llm", "tts", "stt"], "LLM, 음성 합성 및 음성 인식"],
  ] as const)("names %j as a phrase", (services, phrase) => {
    expect(serviceList(services)).toBe(phrase);
  });
});

describe("exemptionNote", () => {
  const all = ["llm", "tts", "stt"] as const;

  it("says both count towards no limit", () => {
    expect(exemptionNote({ turns: true, calls: true }, all)).toBe("텍스트 대화와 음성 통화 모두 시간당 한도에서 제외돼요.");
  });

  it("names what calls need when only text turns are exempt", () => {
    expect(exemptionNote({ turns: true, calls: false }, all)).toBe(
      "개인 LLM을 사용 중이라 텍스트 대화는 시간당 한도에서 제외돼요. 음성 통화도 제외하려면 LLM, 음성 합성 및 음성 인식에 개인 키를 사용하세요.",
    );
  });

  it("says calls are exempt and text turns are not, where speech synthesis alone exempts a call", () => {
    expect(exemptionNote({ turns: false, calls: true }, ["tts"])).toBe(
      "음성 통화는 시간당 한도에서 제외돼요. 텍스트 대화도 제외하려면 개인 LLM을 사용하세요.",
    );
  });

  it("says both count, without claiming every service is the deployer's", () => {
    expect(exemptionNote({ turns: false, calls: false }, ["llm"])).toBe("현재 텍스트 대화와 음성 통화 모두 시간당 한도에 포함돼요.");
  });
});

describe("sayServices", () => {
  const exempting = copy.settings.ownKeys.exempting;

  it.each([
    [["llm"], "이 서버에서는 LLM에 개인 키를 사용하면 음성 통화가 시간당 한도에 포함되지 않아요. 텍스트 대화는 개인 LLM을 사용하면 시간당 한도에서 제외돼요."],
    [["tts"], "이 서버에서는 음성 합성에 개인 키를 사용하면 음성 통화가 시간당 한도에 포함되지 않아요. 텍스트 대화는 개인 LLM을 사용하면 시간당 한도에서 제외돼요."],
  ] as const)("names the exempting keys %j on the settings page", (keys, sentence) => {
    expect(sayServices(exempting, keys)).toBe(sentence);
  });
});
