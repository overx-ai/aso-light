"""Export prices as Excel files using openpyxl."""

from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


HEADER_FONT = Font(bold=True, color="FFFFFF", size=11)
HEADER_FILL = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
HEADER_ALIGNMENT = Alignment(horizontal="center", vertical="center")

HEADERS = ["Territory Code", "Territory Name", "Currency", "Customer Price", "Proceeds"]


class ExcelExportService:
    """Export prices as Excel files."""

    @staticmethod
    def export_prices(
        subscription_name: str,
        prices: list[dict],
    ) -> bytes:
        """Create an Excel workbook with price data.

        Args:
            subscription_name: Name used for the sheet title.
            prices: List of dicts with keys: territory_code, territory_name,
                    currency_code, customer_price, proceeds.

        Returns:
            The workbook serialised as bytes.
        """
        wb = Workbook()
        ws = wb.active
        ws.title = subscription_name[:31]  # Excel sheet name limit

        # Write header row
        for col_idx, header in enumerate(HEADERS, start=1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.font = HEADER_FONT
            cell.fill = HEADER_FILL
            cell.alignment = HEADER_ALIGNMENT

        # Sort prices by territory code for consistent output
        sorted_prices = sorted(prices, key=lambda p: p.get("territory_code", ""))

        for row_idx, price in enumerate(sorted_prices, start=2):
            ws.cell(row=row_idx, column=1, value=price.get("territory_code", ""))
            ws.cell(row=row_idx, column=2, value=price.get("territory_name", ""))
            ws.cell(row=row_idx, column=3, value=price.get("currency_code", ""))
            ws.cell(row=row_idx, column=4, value=price.get("customer_price", 0))
            ws.cell(row=row_idx, column=5, value=price.get("proceeds", 0))

        # Auto-size columns
        for col_idx in range(1, len(HEADERS) + 1):
            col_letter = get_column_letter(col_idx)
            max_length = len(HEADERS[col_idx - 1])
            for row in ws.iter_rows(
                min_row=2,
                max_row=ws.max_row,
                min_col=col_idx,
                max_col=col_idx,
            ):
                for cell in row:
                    if cell.value is not None:
                        max_length = max(max_length, len(str(cell.value)))
            ws.column_dimensions[col_letter].width = max_length + 4

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
