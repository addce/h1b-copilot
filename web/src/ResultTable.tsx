import { useState } from "react";
import type { Cell } from "./api";
import { columnLabel, formatCell, isNumeric, rankedColumn } from "./format";

const FIRST_ROWS = 10;

export default function ResultTable({ columns, rows, truncated }: { columns: string[]; rows: Cell[][]; truncated: boolean }) {
  const [showAll, setShowAll] = useState(false);
  const ranked = rankedColumn(columns, rows);
  const max = ranked < 0 ? 0 : (rows[0][ranked] as number);
  const numeric = columns.map((column, i) => isNumeric(column, rows, i));
  // Names stay on one line; only columns with long text may wrap.
  const className = columns.map((_, i) =>
    numeric[i] ? "number" : rows.every((r) => String(r[i]).length <= 24) ? "nowrap" : undefined);
  const visible = showAll ? rows : rows.slice(0, FIRST_ROWS);

  return (
    <div className="result">
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              {columns.map((column, i) => [
                <th key={i} scope="col" className={className[i]}>{columnLabel(column)}</th>,
                i === ranked && <td key="bar" aria-hidden="true" />,
              ])}
            </tr>
          </thead>
          <tbody>
            {visible.map((row, r) => (
              <tr key={r}>
                {row.map((value, i) => [
                  <td key={i} className={className[i]}>{formatCell(columns[i], value)}</td>,
                  // The number next to it says the same thing, so screen readers can skip the bar.
                  i === ranked && (
                    <td key="bar" className="bar-cell" aria-hidden="true">
                      <span className="bar" style={{ width: `${(100 * (value as number)) / max}%` }} />
                    </td>
                  ),
                ])}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > FIRST_ROWS && (
        <button type="button" className="link" onClick={() => setShowAll(!showAll)}>
          {showAll ? `Show first ${FIRST_ROWS} rows` : `Show all ${rows.length} rows`}
        </button>
      )}
      {truncated && <p className="note">Only the first {rows.length} rows are shown. Ask a narrower question to see the rest.</p>}
    </div>
  );
}
