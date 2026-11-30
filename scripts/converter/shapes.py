"""Saying what a document IS when it is not a test document.

Not every workbook in the To Convert folder is meant to convert. Teams keep reference tables, decision tables and
batch-run evidence in Excel beside their test cases, and when one of those is dropped in, "no test sheet recognised"
reads like a fault in the tool: people re-send the file, or try to make it convert. So when no test sheet was found,
these heuristics try to name the shape instead, and the skip message says plainly that it is not meant to convert.

Nothing here can change a conversion. It is only consulted once a document has already been refused, so the worst a
wrong guess can do is describe a document badly in the report.

To add a shape: write a `_looks_like_*(sheet)` returning a short phrase or None, and list it in SHAPES. The first
match wins, so put the specific shapes before the general ones.
"""
import re

CODE_STYLE = re.compile(r"^[A-Z][A-Z0-9]*(_[A-Z0-9]+)+$")      # LTCH_MASTER_NUM, AIV_REQUEST_ID
YES_OR_NO = {"y", "n", "yes", "no", "na", "n/a", "true", "false"}
NARRATIVE_STEP = re.compile(r"^\s*step\s*\d+\s*[).:]", re.I)

MIN_DATA_ROWS = 5
LONG_CELL = 150            # a cell this long is prose, not a field
HEADER_ROW_DEPTH = 3       # how many rows from the top to try as the header row
SAMPLE_ROWS = 200          # how many rows to read: enough to judge the shape of a sheet of any size
BIG_TABLE = 50             # a table this tall is a record set even when some of its cells hold prose
MOSTLY_SHORT = 0.1         # at most this fraction of a record set's cells may be prose
CHARTER_MAX_ROWS = 40      # one scenario written out is a handful of cells, not a sheet full of them
TEMPLATE_MAX_ROWS = 4      # a blank template carries a header row and an example or two, nothing more


def describe(workbook):
    """A short phrase naming what this workbook looks like, or None when nothing fits."""
    for sheet in workbook.worksheets:
        if sheet.sheet_state != "visible":
            continue
        for shape in SHAPES:
            phrase = shape(sheet)
            if phrase:
                return phrase
    return None


def _cells(sheet, limit=SAMPLE_ROWS):
    """The sheet's values as a list of rows of strings, blank-trimmed, at most `limit` rows."""
    rows = []
    for row in sheet.iter_rows(max_row=min(sheet.max_row, limit), values_only=True):
        values = ["" if v is None else str(v).strip() for v in row]
        if any(values):
            rows.append(values)
    return rows


def _header_and_body(sheet):
    """-> (header row as strings, the rows under it). The header is the first row with two or more filled cells."""
    rows = _cells(sheet)
    for i, row in enumerate(rows[:HEADER_ROW_DEPTH]):
        if sum(1 for v in row if v) >= 2:
            return row, rows[i + 1:]
    return [], []


def _looks_like_data_template(sheet):
    """A form to fill in: database-style column names, and only an example row or two under them. Sheets like this are
    often hundreds of rows tall because the empty rows are formatted, so row height says nothing about content."""
    header, body = _header_and_body(sheet)
    filled = [h for h in header if h]
    if len(filled) < 4 or not body or len(body) > TEMPLATE_MAX_ROWS:
        return None
    if sum(1 for h in filled if CODE_STYLE.match(h)) < max(2, len(filled) // 2):
        return None
    if any(len(v) > LONG_CELL for row in body for v in row):
        return None
    examples = "one sample row" if len(body) == 1 else f"{len(body)} sample rows"
    return (f"a data-entry template ({len(filled)} columns named like database fields with {examples} under them, "
            f"no steps and no expected results) -- a form for loading data, not test cases")


def _looks_like_reference_data(sheet):
    """A table of records: many rows, short cells, column names written like database fields."""
    header, body = _header_and_body(sheet)
    filled = [h for h in header if h]
    if len(filled) < 4 or len(body) < MIN_DATA_ROWS:
        return None
    code_style = sum(1 for h in filled if CODE_STYLE.match(h))
    named_like_fields = code_style >= max(2, len(filled) // 2)
    cells = [v for row in body for v in row if v]
    prose = sum(1 for v in cells if len(v) > LONG_CELL)
    mostly_short = len(body) >= BIG_TABLE and cells and prose / len(cells) < MOSTLY_SHORT
    if not named_like_fields and not mostly_short:
        return None
    if named_like_fields and prose:
        return None
    rows = max(sheet.max_row - 1, len(body))        # the real height, not the sample
    how = "named like database fields" if named_like_fields else "of short values"
    return (f"a table of data records ({rows} rows of {len(filled)} columns {how}, no steps and no expected "
            f"results) -- reference or test data, or an extract from another system")


def _looks_like_decision_table(sheet):
    """Condition columns filled with Yes/No across the rows, and an outcome column."""
    header, body = _header_and_body(sheet)
    if len(body) < MIN_DATA_ROWS or not header:
        return None
    conditions = 0
    for col in range(len(header)):
        values = [row[col].lower() for row in body if col < len(row) and row[col]]
        if len(values) >= MIN_DATA_ROWS and all(v in YES_OR_NO for v in values):
            conditions += 1
    if conditions < 3:
        return None
    return (f"a decision table ({conditions} columns holding only Yes/No values, with the outcome in prose) -- the "
            f"combinations to cover, not the steps to run")


def _looks_like_narrative_scenario(sheet):
    """One scenario written as prose: a few very long cells in one column, often numbered STEP 1), STEP 2)."""
    header, body = _header_and_body(sheet)
    rows = body or _cells(sheet)
    if not rows or sheet.max_row > CHARTER_MAX_ROWS:
        return None                                  # too tall: whatever it is, it is not one scenario
    for col in range(max(len(row) for row in rows)):
        cells = [row[col] for row in rows if col < len(row) and row[col]]
        long_cells = [v for v in cells if len(v) > LONG_CELL]
        if 3 <= len(long_cells) <= CHARTER_MAX_ROWS and len(long_cells) >= len(cells) // 2:
            numbered = sum(1 for v in long_cells if NARRATIVE_STEP.match(v))
            kind = "numbered prose steps" if numbered >= 2 else "prose"
            return (f"one scenario written as {kind} ({len(long_cells)} cells of over {LONG_CELL} characters in a "
                    f"single column, with no separate expected result per step) -- a test charter rather than a "
                    f"test case; ADO's exploratory sessions fit this shape better than a test suite")
    return None


# The first match wins, so the specific shapes come before the general ones.
SHAPES = (_looks_like_decision_table, _looks_like_data_template, _looks_like_reference_data,
          _looks_like_narrative_scenario)
