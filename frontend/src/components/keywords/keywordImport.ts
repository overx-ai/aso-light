import type { KeywordImportRow } from "@/types";

export const MAX_IMPORT_ROWS = 500;

type Column = keyof KeywordImportRow;

// Names used by Astro and other ASO tools, compared without case, spaces and punctuation.
const COLUMN_NAMES: Record<string, Column> = {
  keyword: "keyword",
  store: "store",
  country: "store",
  popularity: "popularity",
  difficulty: "difficulty",
  rank: "rank",
  ranking: "rank",
  position: "rank",
  currentranking: "rank",
  recordedat: "recorded_at",
  lastupdate: "recorded_at",
  date: "recorded_at",
};

// Other forms are ambiguous: Date() reads 01.12.2026 as January, and 12/01/2026 as local midnight,
// which is the day before in UTC.
const ISO_DATE = /^\d{4}-\d{2}-\d{2}/;

const NUMBER_COLUMNS = ["popularity", "difficulty", "rank"] as const;

export interface ParsedImport {
  rows: KeywordImportRow[];
  /** Lines of a table whose number or date cannot be read. */
  unreadable: number[];
}

/** Rows of cells; a quoted cell may hold separators, line breaks and doubled quotes. */
function splitCells(text: string, separators: string): string[][] {
  const rows: string[][] = [[""]];
  let quoted = false;
  for (let i = 0; i < text.length; i += 1) {
    const char = text[i];
    const row = rows[rows.length - 1];
    const cell = row[row.length - 1];
    if (quoted) {
      if (char !== '"') row[row.length - 1] += char;
      else if (text[i + 1] === '"') {
        row[row.length - 1] += '"';
        i += 1;
      } else quoted = false;
    } else if (char === '"' && cell.trim() === "") {
      row[row.length - 1] = "";
      quoted = true;
    } else if (separators.includes(char)) row.push("");
    else if (char === "\n") rows.push([""]);
    else row[row.length - 1] += char;
  }
  return rows;
}

function columnOf(cell: string): Column | undefined {
  return COLUMN_NAMES[cell.toLowerCase().replace(/[^a-z]/g, "")];
}

function tableRow(
  cells: string[],
  columns: (Column | undefined)[],
  defaultStore: string,
): KeywordImportRow | null {
  const values: Partial<Record<Column, string>> = {};
  columns.forEach((column, i) => {
    const value = cells[i]?.trim();
    if (column && value) values[column] = value;
  });
  const row: KeywordImportRow = {
    keyword: values.keyword ?? "",
    store: values.store ?? defaultStore,
  };
  for (const column of NUMBER_COLUMNS) {
    const value = values[column];
    if (value === undefined) continue;
    if (!/^#?\d+$/.test(value)) return null;
    row[column] = Number(value.replace("#", ""));
  }
  if (values.recorded_at) {
    const date = new Date(values.recorded_at);
    if (!ISO_DATE.test(values.recorded_at) || Number.isNaN(date.getTime()))
      return null;
    row.recorded_at = date.toISOString();
  }
  return row;
}

/** A table when its first line names a "keyword" column, else a list of keywords. */
export function parseKeywordImport(
  text: string,
  defaultStore: string,
): ParsedImport {
  const clean = text.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n");
  const [firstLine = ""] = clean.trimStart().split("\n");
  const separator = [";", "\t", ","].find((s) => firstLine.includes(s)) ?? ",";
  const table = splitCells(clean, separator);
  const header = table.findIndex((cells) => cells.some((cell) => cell.trim()));
  const columns = (table[header] ?? []).map(columnOf);
  if (!columns.includes("keyword")) {
    const seen = new Map<string, KeywordImportRow>();
    for (const cell of splitCells(clean, ",;\t").flat()) {
      const keyword = cell.trim();
      const key = keyword.toLowerCase();
      if (keyword && !seen.has(key)) {
        seen.set(key, { keyword, store: defaultStore });
      }
    }
    return { rows: [...seen.values()], unreadable: [] };
  }

  const rows: KeywordImportRow[] = [];
  const unreadable: number[] = [];
  table.slice(header + 1).forEach((cells, i) => {
    if (cells.every((cell) => !cell.trim())) return;
    const row = tableRow(cells, columns, defaultStore);
    if (row) rows.push(row);
    else unreadable.push(header + i + 2);
  });
  return { rows, unreadable };
}
