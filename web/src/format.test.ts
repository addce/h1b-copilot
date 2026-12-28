import { expect, test } from "vitest";
import { columnLabel, formatCell, rankedColumn } from "./format";

test("column names become readable labels", () => {
  expect(columnLabel("lca_count")).toBe("LCAs");
  expect(columnLabel("median_yearly_wage")).toBe("Median yearly wage");
  expect(columnLabel("level_1_pct")).toBe("Level 1 %");
  expect(columnLabel("company")).toBe("Company");
});

test("numbers are formatted by what they measure", () => {
  expect(formatCell("lca_count", 12972)).toBe("12,972");
  expect(formatCell("median_wage", 187253)).toBe("$187,253");
  expect(formatCell("median_yearly_wage", 129000)).toBe("$129,000");
  expect(formatCell("level_1_pct", 26.2)).toBe("26.2%");
  expect(formatCell("fiscal_year", 2026)).toBe("2026");
  expect(formatCell("pw_wage_level", 1)).toBe("1");
  expect(formatCell("lca_count", null)).toBe("Not given");
});

test("bars follow the ranked measure, not years or unsorted columns", () => {
  expect(rankedColumn(["company", "lca_count", "median_wage"], [["A", 9, 1], ["B", 5, 3], ["C", 2, 2]])).toBe(1);
  expect(rankedColumn(["fiscal_year", "lca_count"], [[2026, 5], [2025, 9], [2024, 1]])).toBe(-1);
  expect(rankedColumn(["company", "lca_count"], [["A", 9], ["B", 5]])).toBe(-1);
  expect(rankedColumn(["change_pct"], [[5], [1], [-3]])).toBe(-1);
});
