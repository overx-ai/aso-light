import { describe, expect, it } from "vitest";

import { availabilityQuestion } from "@/lib/availabilityQuestion";

const NAMES = ["Austria", "Belgium", "Chile", "Denmark", "Estonia", "France", "Ghana"];
const territories = NAMES.map((territory_name, i) => ({
  territory_code: territory_name.slice(0, 2),
  territory_name,
  available: i !== 6,
}));
const off = (...names: string[]) => new Set(names.map((n) => n.slice(0, 2)));

describe("availabilityQuestion", () => {
  it("asks nothing when no country is turned off", () => {
    expect(availabilityQuestion(territories, off("Ghana"))).toBeNull();
    expect(availabilityQuestion(territories, off())).toBeNull();
  });

  it("names the countries that are turned off and counts what stays", () => {
    expect(availabilityQuestion(territories, off("Ghana", "France"))).toBe(
      "Turn off 1 country: France? New customers there can no longer get the app. It stays on sale in 5 countries.",
    );
  });

  it("does not count a country that is only being turned on", () => {
    expect(availabilityQuestion(territories, off("France"))).toContain(
      "It stays on sale in 5 countries.",
    );
    expect(
      availabilityQuestion(territories, off(...NAMES.slice(0, 6))),
    ).toContain("nothing is turned off until Apple has turned on a new one");
  });

  it("names at most five", () => {
    expect(
      availabilityQuestion(territories, off(...NAMES.slice(1))),
    ).toBe(
      "Turn off 5 countries: Belgium, Chile, Denmark, Estonia, France? New customers there can no longer get the app. It stays on sale in 1 country.",
    );
    expect(
      availabilityQuestion(
        [...territories, { territory_code: "ZZ", territory_name: "Zambia", available: true }],
        off(...NAMES),
      ),
    ).toBe(
      "Turn off 6 countries: Austria, Belgium, Chile, Denmark, Estonia and 1 more? New customers there can no longer get the app. It stays on sale in 1 country.",
    );
  });
});
