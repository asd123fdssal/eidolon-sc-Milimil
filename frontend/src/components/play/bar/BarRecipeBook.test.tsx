import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { RecipeCard } from "@/components/play/bar/BarRecipeBook";
import { barCatalog } from "@/lib/barCatalogFixture";

const mixed = barCatalog().filter((drink) => drink.method !== "bottle");

describe("localized recipe cards", () => {
  it("renders every cocktail's name, printed price, method and catalog description as text", () => {
    expect(mixed).toHaveLength(24);
    for (const drink of mixed) {
      const card = renderToStaticMarkup(<RecipeCard drink={drink} />);
      expect(card).toContain(drink.name);
      expect(card).toMatch(/\$\d+/);
      expect(card).toContain(drink.description);
      expect(card).toContain(drink.method === "mix" ? "5초 미만으로 섞기" : "5초 이상 블렌딩");
      expect(card.includes("얼음 추가")).toBe(drink.ice);
      expect(card.includes("숙성")).toBe(drink.aged);
    }
  });

  it("continues to show amounts and optional ingredients with an older catalog", () => {
    const original = mixed.find((drink) => drink.id === "sugar-rush")!;
    const card = renderToStaticMarkup(<RecipeCard drink={{ ...original, description: undefined }} />);
    expect(card).toContain("Adelhyde <strong>2</strong>");
    expect(card).toContain("Karmotrine <strong>선택</strong>");
    expect(card).not.toContain("Bronson Extract");
  });
});
