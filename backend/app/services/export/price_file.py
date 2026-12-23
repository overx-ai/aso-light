"""Read a price file that has the layout of our exports."""

from __future__ import annotations

import csv
import io
import math
import re
from collections import Counter
from collections.abc import Sequence
from typing import Any

from openpyxl import load_workbook

from app.services.export.csv import HEADERS

MAX_PRICE_FILE_BYTES = 1024 * 1024

_CODE, _CURRENCY, _PRICE = 0, 2, 3
# "1.200" is 1200 in a German file, so a written price has at most two decimals.
_WRITTEN_PRICE = re.compile(r"[0-9]+(\.[0-9]{1,2})?")

EMPTY_FILE_DETAIL = "The file is empty."
FILE_TYPE_DETAIL = "Use an .xlsx or .csv file. Save an older .xls file as .xlsx first."
TOO_LARGE_DETAIL = f"The file is larger than {MAX_PRICE_FILE_BYTES // (1024 * 1024)} MB."
HEADER_DETAIL = f"The first row must have the columns of an exported file: {', '.join(HEADERS)}."
UNREADABLE_XLSX_DETAIL = "This is not a readable Excel file."
UNREADABLE_CSV_DETAIL = "This is not a readable CSV file. Save it with UTF-8 encoding."


class PriceFileError(Exception):
    """The file cannot be read at all. The message is for users."""


def read_price_file(filename: str, data: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    """The prices, and the territory codes of the rows without a usable price.

    A price that cannot be read must never become 0: the nearest Apple price would be the lowest one.
    A territory listed twice has no usable price either.
    """
    name = filename.lower()
    if not data:
        raise PriceFileError(EMPTY_FILE_DETAIL)
    if len(data) > MAX_PRICE_FILE_BYTES:
        raise PriceFileError(TOO_LARGE_DETAIL)
    if name.endswith(".csv"):
        rows = _csv_rows(data)
    elif name.endswith(".xlsx"):
        rows = _xlsx_rows(data)
    else:
        raise PriceFileError(FILE_TYPE_DETAIL)

    header = rows[0] if rows else []
    if any(_text(header, i).lower() != HEADERS[i].lower() for i in (_CODE, _CURRENCY, _PRICE)):
        raise PriceFileError(HEADER_DETAIL)

    prices: list[dict[str, Any]] = []
    skipped: list[str] = []
    coded = [(_text(row, _CODE).upper(), row) for row in rows[1:]]
    listed = Counter(code for code, _ in coded)
    for code, row in coded:
        if not code:
            continue
        price = _price(row) if listed[code] == 1 else None
        if price is None:
            skipped.append(code)
        else:
            prices.append({
                "territory_code": code, "currency_code": _text(row, _CURRENCY).upper(), "customer_price": price,
            })
    return prices, list(dict.fromkeys(skipped))


def _text(row: Sequence[Any], column: int) -> str:
    value = row[column] if len(row) > column else None
    return "" if value is None else str(value).strip()


def _price(row: Sequence[Any]) -> float | None:
    value, text = row[_PRICE] if len(row) > _PRICE else None, _text(row, _PRICE)
    is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if not is_number and not _WRITTEN_PRICE.fullmatch(text):
        return None
    price = float(text)
    return price if math.isfinite(price) and price > 0 else None


def _csv_rows(data: bytes) -> list[Sequence[Any]]:
    try:
        text = data.decode("utf-8-sig")
        # Excel in many European languages separates with semicolons and writes 4,99.
        semicolons = ";" in text.partition("\n")[0]
        rows = list(csv.reader(io.StringIO(text), delimiter=";" if semicolons else ","))
    except (csv.Error, ValueError) as exc:
        raise PriceFileError(UNREADABLE_CSV_DETAIL) from exc
    if semicolons:
        return [[cell.replace(",", ".") if i == _PRICE else cell for i, cell in enumerate(row)] for row in rows]
    # An unquoted 4,99 makes the row longer than the header, and its price column would say 4.
    return [row if len(row) <= len(rows[0]) else row[:_PRICE] for row in rows]


def _xlsx_rows(data: bytes) -> list[Sequence[Any]]:
    try:
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        try:
            # A percent cell showing 5% holds 0.05, which is no price.
            return [
                [None if "%" in (cell.number_format or "") else cell.value for cell in row]
                for row in book.active.iter_rows()
            ]
        finally:
            book.close()
    # A damaged workbook surfaces as ParseError, zlib.error, KeyError, TypeError and others.
    except Exception as exc:
        raise PriceFileError(UNREADABLE_XLSX_DETAIL) from exc
