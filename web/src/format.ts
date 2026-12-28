import type { Cell } from "./api";

const NAMES: Record<string, string> = {
  soc_code: "Job code",
  soc_title: "Occupation",
  worksite_city: "City",
  worksite_state: "State",
  pw_wage_level: "Wage level",
};
const SHORT = new Map([["lca", "LCA"], ["lcas", "LCAs"], ["h1b", "H-1B"], ["pct", "%"], ["soc", "SOC"], ["fy", "FY"]]);

/** "median_yearly_wage" -> "Median yearly wage", "lca_count" -> "LCAs" */
export function columnLabel(column: string): string {
  if (NAMES[column]) return NAMES[column];
  const text = column
    .replace(/^(lca|num|total)_count$/, "lcas")
    .split("_")
    .map((word) => SHORT.get(word) ?? word)
    .join(" ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Numbers that name something (a year, a level, a month) instead of measuring it. */
const isLabel = (column: string) => /year$|^year|level$|month|^rank$/.test(column) && !/wage$|yearly/.test(column);
const isMoney = (column: string) => /wage|salary|pay/.test(column) && !/level|count|share|pct|percent/.test(column);
const isPercent = (column: string) => /pct|percent/.test(column);

export function formatCell(column: string, value: Cell): string {
  if (value === null) return "Not given";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "string" || isLabel(column)) return String(value);
  if (isMoney(column)) return `$${Math.round(value).toLocaleString("en-US")}`;
  const text = value.toLocaleString("en-US", { maximumFractionDigits: 2 });
  return isPercent(column) ? `${text}%` : text;
}

export const isNumeric = (column: string, rows: Cell[][], index: number) =>
  !isLabel(column) && rows.some((r) => r[index] !== null) &&
  rows.every((r) => r[index] === null || typeof r[index] === "number");

/** The column to draw bars for: the measure the rows are ranked by. -1 when the table is not a ranking. */
export function rankedColumn(columns: string[], rows: Cell[][]): number {
  if (rows.length < 3) return -1;
  return columns.findIndex((column, i) => {
    if (!isNumeric(column, rows, i)) return false;
    const values = rows.map((r) => r[i]);
    return values.every((v, k) => typeof v === "number" && v >= 0 && (k === 0 || v <= (values[k - 1] as number)))
      && values[0] !== values[values.length - 1];
  });
}
