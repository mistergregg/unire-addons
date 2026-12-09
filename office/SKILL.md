---
name: office
description: Create, edit, convert and preview office documents - Excel (.xlsx), Word (.docx), PowerPoint (.pptx), OpenDocument and PDF - with openpyxl, python-docx, python-pptx, reportlab and headless LibreOffice (unire-office). Use when the task involves a spreadsheet, a report or letter as a Word file, a slide deck, a PDF, CSV-to-Excel conversion, formulas, charts in a workbook, or any file the owner will open in Office.
---

# Office documents add-on

When to use: the owner wants a spreadsheet, document, presentation or PDF, or gives you one to read or change.

## Tools

- Python libraries (`office-python`, or `/opt/office/bin/python`; also plain `python3` when no other Python add-on is on; if there is one, `python3` is that add-on's Python, which does not have these libraries, so use `office-python`): `openpyxl` (xlsx: cells, formulas, styles, charts), `python-docx` (docx), `python-pptx` (pptx), `reportlab` (PDF from scratch), `pandas` (tables, CSV), `pypdf` and `pdfplumber` (read, merge, split PDFs).
- `unire-office convert <file> <pdf|docx|xlsx|pptx|odt|ods|odp|csv> [outdir]` - convert with headless LibreOffice.
- `unire-office recalc <file.xlsx>` - recalculate formulas in place. openpyxl writes formulas without results, so run this before you read values back or share the file; otherwise some viewers show empty cells.
- `unire-office preview <file> <out.png>` - first page as a picture.

## How to work

1. Write the file with a script you can rerun (keep the script outside the repo, for example in /tmp). Save the document itself under /workspace: in the project if the owner wants it there, otherwise next to the repos (for example /workspace/out/report.docx), which is not committed. The owner watches files under /workspace in Unire's side panel as you save them, so save after each section, table or sheet, not only at the end.
2. Use real formulas (`=SUM(B2:B9)`), not pasted results, when the owner will change the numbers. Then `unire-office recalc`.
3. Look at the result: `unire-office preview file.xlsx /tmp/preview.png`, open the PNG, fix what looks wrong (cut-off columns, overflowing text, missing headings).
4. Check for errors in a workbook: load it with `openpyxl.load_workbook(path, data_only=True)` after recalc and make sure no cell holds `#REF!`, `#DIV/0!`, `#NAME?` or `#VALUE!`.
5. Share the result: `unire share /tmp/report.xlsx` (docx, xlsx, pptx, odt, ods, odp and pdf, up to 5 MB, show as a card the owner can download). Also share the preview PNG so they can see it without opening the file.

## Tips

- Give columns a width and a bold header row; set number formats (`'#,##0.00'`, `'0%'`, dates) instead of rounding values.
- Keep one table per sheet, headers in row 1, no merged cells in data ranges.
- Word: use the built-in styles (`Heading 1`, `List Bullet`, `Table Grid`), not manual font sizes.
- Slides: one idea per slide, text of at least 18 pt, use the blank or title-and-content layout.
- Do not put secrets or personal data in a file just because it was in the chat.
- Editing a file the owner gave you: change a copy, keep their formatting, and say what you changed.
