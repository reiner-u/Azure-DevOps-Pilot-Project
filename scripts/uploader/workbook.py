"""Reading one sheet of an import workbook back into test cases, exactly as the reviewer left it.

The sheet is the converter's two-row layout (see converter.writer): a title row per test case (Work Item Type = Test
Case) followed by its step rows. Columns are found by their header, not their position, so a workbook from an older
version of the tool (no Pre Condition column) or one where somebody moved a column still reads correctly.

Pictures: the converter cannot put pictures in a workbook, so it saves them under attachments/ next to the workbook and
names them in the Description. Those lines are read back here so the upload can attach each picture to the test case:
an expected-result picture to the last step, a picture from any other cell to the test case as a whole (which step it
belongs to is not something the source says).
"""
import hashlib
import os
import re
from dataclasses import dataclass, field
from typing import Optional

import openpyxl

from . import steps_xml

TITLE_ROW_TYPE = "Test Case"
NOT_A_FIELD = {"ID", "Work Item Type", "Test Step", "Step Action", "Step Expected", "State"}
# State is left to Azure DevOps: a new test case always starts in its first state (Design), whatever a sheet says.
SYSTEM_FIELDS = {"Title": "System.Title", "Area Path": "System.AreaPath", "Iteration Path": "System.IterationPath",
                 "Description": "System.Description", "Assigned To": "System.AssignedTo", "Tags": "System.Tags"}
EXPECTED_PICTURES = re.compile(r"^Expected result images?: (.+?) \(the source has", re.MULTILINE)
OTHER_PICTURE = re.compile(r"^Picture in the (.+?) cell: (.+?) \(images cannot be imported", re.MULTILINE)
SCENARIO_ID = re.compile(r"^Source scenario ID: (.*)$", re.MULTILINE)
VERSION_SUFFIX = re.compile(r"_AzureDevOps_Import_V\d+$", re.IGNORECASE)
TAG_PREFIX = "tc-upload:"


class WorkbookError(Exception):
    """The file or sheet cannot be uploaded as it is; the message says why."""


@dataclass
class Picture:
    path: str                      # absolute
    step: Optional[int] = None     # 1-based step number it belongs to, or None for the test case as a whole
    where: str = ""                # which source cell it came from, for the report


@dataclass
class SheetCase:
    row: int                                          # the title row's number in the sheet
    values: dict = field(default_factory=dict)        # {header: cell value} of the title row, blanks left out
    steps: list = field(default_factory=list)         # [(action, expected or None)]
    pictures: list = field(default_factory=list)      # [Picture]
    missing_pictures: list = field(default_factory=list)   # named in the Description but not on disk
    key: str = ""                                     # what the duplicate guard knows this case by (see case_keys)

    @property
    def title(self):
        return self.values.get("Title") or ""

    @property
    def tag(self):
        return TAG_PREFIX + self.key


def import_sheets(path):
    """[(sheet name, number of test cases)] for every sheet of the workbook that is in the import layout."""
    try:
        book = openpyxl.load_workbook(path, read_only=True)
    except Exception as e:
        raise WorkbookError(f"cannot open {os.path.basename(path)}: {e}") from None
    found = []
    try:
        for ws in book.worksheets:
            rows = ws.iter_rows(values_only=True)
            headers = [str(v).strip() if v is not None else "" for v in next(rows, ())]
            if "Work Item Type" not in headers or "Title" not in headers:
                continue
            kind = headers.index("Work Item Type")
            count = sum(1 for r in rows if len(r) > kind and r[kind] == TITLE_ROW_TYPE)
            found.append((ws.title, count))
    finally:
        book.close()
    return found


def read_sheet(path, sheet):
    """The test cases on one sheet, in order, each with a duplicate-guard key."""
    try:
        book = openpyxl.load_workbook(path, read_only=True)
    except Exception as e:
        raise WorkbookError(f"cannot open {os.path.basename(path)}: {e}") from None
    if sheet not in book.sheetnames:
        raise WorkbookError(f"{os.path.basename(path)} has no sheet called {sheet!r}")
    rows = list(book[sheet].iter_rows(values_only=True))
    book.close()
    if not rows:
        raise WorkbookError(f"sheet {sheet!r} is empty")
    headers = [str(v).strip() if v is not None else "" for v in rows[0]]
    for needed in ("Work Item Type", "Title", "Test Step", "Step Action", "Step Expected"):
        if needed not in headers:
            raise WorkbookError(f"sheet {sheet!r} has no {needed!r} column, so it is not an import sheet")
    col = {name: i for i, name in enumerate(headers) if name}

    def cell(row, name):
        i = col.get(name)
        value = row[i] if i is not None and i < len(row) else None
        return value.strip() if isinstance(value, str) else value

    cases, current = [], None
    for number, row in enumerate(rows[1:], 2):
        if cell(row, "Work Item Type") == TITLE_ROW_TYPE:
            current = SheetCase(row=number, values={h: cell(row, h) for h in col
                                                    if cell(row, h) not in (None, "")})
            cases.append(current)
        elif current is not None and cell(row, "Test Step") not in (None, ""):
            action = cell(row, "Step Action")
            expected = cell(row, "Step Expected")
            current.steps.append((str(action) if action is not None else "",
                                  str(expected) if expected not in (None, "") else None))
    folder = os.path.dirname(os.path.abspath(path))
    for case in cases:
        _read_pictures(case, folder)
    _give_keys(cases, path, sheet)
    return cases


def _read_pictures(case, folder):
    text = steps_xml.plain_text(str(case.values.get("Description") or ""))
    found = []
    for match in EXPECTED_PICTURES.finditer(text):
        for name in (p.strip() for p in match.group(1).split(",")):
            found.append(Picture(os.path.join(folder, name), len(case.steps) or None, "Expected Result"))
    for match in OTHER_PICTURE.finditer(text):
        found.append(Picture(os.path.join(folder, match.group(2).strip()), None, match.group(1)))
    for picture in found:
        (case.pictures if os.path.isfile(picture.path) else case.missing_pictures).append(picture)


def document_name(path):
    """The source document a workbook came from: the file name without the _AzureDevOps_Import_V<n> part, so V1 and V2
    of one document count as the same document."""
    return VERSION_SUFFIX.sub("", os.path.splitext(os.path.basename(path))[0])


def _give_keys(cases, path, sheet):
    """Each case's key: document, sheet, scenario ID and title (with a counter for an exact repeat). Scenario IDs alone are
    not unique in our documents (duplicates, "TBD", blanks), and a key must survive the document being converted again,
    so it cannot use the row number or the V number."""
    seen = {}
    for case in cases:
        text = steps_xml.plain_text(str(case.values.get("Description") or ""))
        match = SCENARIO_ID.search(text)
        scenario = match.group(1).strip() if match else ""
        base = "|".join((document_name(path).lower(), sheet.lower(), scenario.lower(), case.title.lower()))
        seen[base] = seen.get(base, 0) + 1
        case.key = hashlib.sha1(f"{base}|{seen[base]}".encode("utf-8")).hexdigest()[:16]


def field_headers(cases):
    """Every header that carries a value for at least one case and should become a work item field."""
    headers = []
    for case in cases:
        for header in case.values:
            if header not in NOT_A_FIELD and header not in headers:
                headers.append(header)
    return headers
