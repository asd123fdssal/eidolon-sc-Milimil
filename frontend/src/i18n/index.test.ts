import { describe, expect, it } from "vitest";

import { copy } from "./index";
import { ko } from "./ko";
import { zh } from "./zh";

/** 把文案树摊平成「路径 → 文案」，函数形式的文案用占位参数调用一次，第三项标明它是不是函数。
 * 键名里可以有点（模型名 `s2.1-pro`），路径只用来报错。 */
function leaves(tree: object, prefix = ""): [string, string, boolean][] {
  return Object.entries(tree).flatMap(([key, value]): [string, string, boolean][] => {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") return [[path, value, false]];
    if (typeof value === "function") return [[path, String(value("甲", "乙", "丙")), true]];
    return leaves(value, path);
  });
}

describe("界面文案", () => {
  it("기본 UI 언어는 한국어", () => {
    expect(copy).toBe(ko);
  });

  it("한국어 문구에 누락된 항목이나 번역되지 않은 본문이 없다", () => {
    const korean = leaves(ko);
    const signature = ([path, , callable]: [string, string, boolean]) => [path, callable];
    expect(korean.map(signature).sort()).toEqual(leaves(zh).map(signature).sort());
    for (const [path, text] of korean) {
      expect(text.trim(), path).not.toBe("");
      if (path.endsWith(".ja")) continue;
      expect(text.replace(/[甲乙丙]/g, ""), path).not.toMatch(/[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}�⁇]/u);
    }
  });

  it("每一条都有字", () => {
    const empty = leaves(zh).filter(([, text]) => text.trim() === "");
    expect(empty).toEqual([]);
  });

  it("带参数的文案把参数放进句子里", () => {
    const withArgs = leaves(zh).filter(([, , called]) => called);
    for (const [path, text] of withArgs) expect(text, path).toMatch(/甲/);
  });
});
