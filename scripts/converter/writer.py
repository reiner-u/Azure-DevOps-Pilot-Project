"""Building the import workbook: a Read Me sheet plus one sheet per Variant, in the layout ADO Test Plans import expects.

Layout of an import sheet: two kinds of rows per test case.
  * a title row: Work Item Type = Test Case, Title, Area Path, State, Description, and the project's own fields:
    Pre Condition, Automated, Automation Comment (names in settings.py)
  * one row per step beneath it: Test Step (number), Step Action, Step Expected
The expected result sits on the last step only. ID and Assigned To stay blank (ADO creates new test cases). ADO's built-in
Automation status is not written: it starts at Not Automated, and only ADO can set it to Automated, when a test case is
linked to an automated test.

Description, Pre Condition and Automation Comment are HTML fields in ADO: a plain line break there is lost on import (the
lines run together), so those cells are written as HTML, with <br/> between lines and &, < and > escaped (see html_lines).
"""
import html

from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import settings
from .automation import ado_automated, says_more_than_the_field

BASE_HEADERS = ["ID", "Work Item Type", "Title", "Test Step", "Step Action", "Step Expected", "Area Path", "Assigned To",
                "State", "Description"]
BASE_WIDTHS = [12, 18, 42, 12, 85, 75, 48, 28, 14, 55]
FIELD_HEADERS = [settings.PRECONDITION_FIELD, settings.AUTOMATED_FIELD, settings.AUTOMATION_COMMENT_FIELD]
FIELD_WIDTHS = [60, 12, 40]
# Column widths (Title, Description, Step Action, Step Expected, Pre Condition) used to guess how tall a row has to be
TITLE_WIDTH, DESCRIPTION_WIDTH, ACTION_WIDTH, EXPECTED_WIDTH, PRECONDITION_WIDTH = 42, 55, 85, 75, 60


ITERATION_HEADER, ITERATION_WIDTH = "Iteration Path", 48
TAGS_WIDTH = 14


def headers(iteration=False, tags=False):
    """The import sheet's header row. The project's own fields only when pre-conditions go to their field; Tags only on
    the sheets of a bilingual document (each case's language); Iteration Path only when the run sets one. So a run
    without them writes exactly what it always did."""
    return (BASE_HEADERS + (FIELD_HEADERS if settings.PRECONDITIONS_IN_FIELD else [])
            + ([settings.TAGS_HEADER] if tags else []) + ([ITERATION_HEADER] if iteration else []))


def widths(iteration=False, tags=False):
    return (BASE_WIDTHS + (FIELD_WIDTHS if settings.PRECONDITIONS_IN_FIELD else [])
            + ([TAGS_WIDTH] if tags else []) + ([ITERATION_WIDTH] if iteration else []))


HEADERS = headers()          # kept for anything that reads the module's header list directly


def description(case):
    """The Description of a test case: where it came from, plus anything in the source row that has no column of its own."""
    present = case.fields_present
    lines = [f"Source scenario ID: {case.scenario_id or '(blank in source)'}"]
    if case.title_full:
        lines.append(f"Full source description: {case.title_full}")
    if "br" in present:
        lines.append(f"Business requirement ID: {case.requirement_id or '(blank in source)'}")
    if "type" in present:
        lines.append(f"Test scenario type: {case.scenario_type or '(blank in source)'}")
    if case.subject:
        lines.append(f"Subject: {case.subject}")
    if "author" in present:
        lines.append(f"Original author: {case.author or '(blank in source)'}")
    if "auto" in present:
        if not settings.PRECONDITIONS_IN_FIELD:
            lines.append(f"{case.automated_label}: {case.automated or '(blank in source)'}")
        elif says_more_than_the_field(case):
            # the Automated field holds only Yes or No: keep the source's words when they say more than that
            lines.append(f"{case.automated_label} in the source: {case.automated or '(blank)'}")
    if case.automation_notes and not settings.PRECONDITIONS_IN_FIELD:
        lines.append(f"Automation notes: {case.automation_notes}")       # otherwise in the Automation Comment field
    if case.section:
        lines.append(f"Section: {case.section}")
    for label, text in case.extras:
        lines.append(f"{label}: {text}")
    if case.variant_note:
        lines.append(case.variant_note)
    if case.image_files:
        many = len(case.image_files) > 1
        what = "a picture here as well as text" if case.expected else "a picture here instead of text"
        lines.append(f"Expected result image{'s' if many else ''}: {', '.join(case.image_files)} (the source has {what}; "
                     f"images cannot be imported, so attach {'them' if many else 'it'} to the last step in ADO)")
    for column, path in case.other_files:
        lines.append(f"Picture in the {column} cell: {path} (images cannot be imported; attach it to the step it belongs to in ADO)")
    return "\n".join(lines)


LINE_BREAK = "<br/>\n"


def html_lines(text):
    """Text for an ADO HTML field (Description, Pre Condition). ADO joins plain lines into one there, so lines are separated
    by <br/>; the newline after each tag only keeps the cell readable in Excel. &, < and > are escaped first, or a source
    placeholder such as '< randomized question >' would be read as a tag and vanish."""
    if not text:
        return text
    return LINE_BREAK.join(html.escape(line, quote=False) for line in str(text).split("\n"))


def plain_lines(text):
    """The reverse of html_lines: the text as the source had it (for checks and tests)."""
    if not text:
        return text
    return "\n".join(html.unescape(line) for line in str(text).split(LINE_BREAK))


def estimate_row_height(texts_and_widths):
    """Excel does not auto-fit rows when a file is written, so guess the height from the longest wrapped text."""
    lines = 1
    for text, width in texts_and_widths:
        if not text:
            continue
        wrapped = sum(max(1, -(-len(part) // max(1, int(width * 1.05)))) for part in str(text).split("\n"))
        lines = max(lines, wrapped)
    return min(409, 15 * lines + 4)


def write_sheet(workbook, name, cases, area_path, state, iteration_path="", tags=""):
    """Add one import sheet with all the cases (title row, then step rows). `tags`: the tag every case gets (its
    language, for a bilingual document), or "" for none."""
    ws = workbook.create_sheet(name)
    ws.append(headers(bool(iteration_path), bool(tags)))
    for index, width in enumerate(widths(bool(iteration_path), bool(tags)), 1):
        ws.column_dimensions[get_column_letter(index)].width = width
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F3864")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    blank_fields = [None] * ((len(FIELD_HEADERS) if settings.PRECONDITIONS_IN_FIELD else 0) + bool(tags)
                             + bool(iteration_path))
    iteration = ([tags] if tags else []) + ([iteration_path] if iteration_path else [])
    for case in cases:
        text = description(case)
        # all three free-text fields are HTML in ADO (Automation Comment's type was read from ADO on Dec 3)
        fields = ([html_lines(case.precondition), ado_automated(case), html_lines(case.automation_notes)]
                  if settings.PRECONDITIONS_IN_FIELD else [])
        ws.append([None, "Test Case", case.title, None, None, None, area_path, None, state, html_lines(text)]
                  + fields + iteration)
        ws.row_dimensions[ws.max_row].height = estimate_row_height(
            [(case.title, TITLE_WIDTH), (text, DESCRIPTION_WIDTH), (case.precondition, PRECONDITION_WIDTH)])
        last_step = len(case.steps)
        for number, action in enumerate(case.steps, 1):
            if case.expected_per_step:
                expected = case.expected_per_step[number - 1]
            else:
                expected = case.expected if number == last_step else None
            ws.append([None, None, None, number, action, expected, None, None, None, None] + blank_fields)
            ws.row_dimensions[ws.max_row].height = estimate_row_height([(action, ACTION_WIDTH), (expected, EXPECTED_WIDTH)])
    wrap_top = Alignment(wrap_text=True, vertical="top")
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = wrap_top
    ws.freeze_panes = "A2"


PRECONDITION_EXPLANATION = (
    "The source Pre-condition goes into the Pre Condition field (the Test Case form labels it Pre Requisite), in the "
    "source's own words (a clean numbered list one item per line). The Steps are the source Execution text: one step per number when it is a numbered list, otherwise one "
    "step per sentence. The Expected Result sits on the last step, unless it is a numbered list exactly as long as the "
    "numbered steps: then item 1 is on step 1, item 2 on step 2 and so on (the conversion report names those). A case "
    "with pre-conditions but no Execution steps gets one step saying so, to carry its Expected Result; the conversion report names those cases.")
SOURCE_MAPPING_WITH_FIELDS = (
    "Title = the source description; Pre Condition = the source pre-condition; Automated = Yes when the source marks the case "
    "automated in an Automated column, otherwise No (ADO's default); Automation Comment = the source's Automation Notes; "
    "Description = scenario ID, business requirement ID, scenario type and author where the source has them, the source's "
    "automated wording when it says more than yes or no, the section heading and any other source columns; Step Expected = "
    "source Expected Result. ADO's built-in Automation status is left at Not Automated: only ADO sets it, when a test case "
    "is linked to an automated test.")


def write_read_me(workbook, feature, source_name, variants, legacy, bilingual, has_images, area_path, state,
                  automation_column=None, iteration_path=""):
    """The first sheet: what this workbook is and how to import it.
    `automation_column` is the source column the manual/automated split was made on, or None when nothing was split."""
    ws = workbook.active
    ws.title = "Read Me"
    summary = "Each sheet contains " + " / ".join(f"{len(v.cases)} test cases ({v.name})" for v in variants) + "."
    names = [v.name for v in variants]
    sheet_names = " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
    if legacy:
        purpose = f"Prepared from the EN and FR worksheets in {source_name}."
        import_text = f"Import {sheet_names} separately in Azure DevOps. " + summary
        important = ("Import the English sheet and then the French sheet into the same suite: each test case is tagged "
                     "English or French. Delete earlier imports of the same file first to avoid duplicates.")
    else:
        sheets = sorted({v.src_sheet for v in variants})
        purpose = f"Prepared from the worksheet(s) {', '.join(repr(s) for s in sheets)} in {source_name}."
        import_text = "Import each sheet separately in Azure DevOps (one sheet per target suite). " + summary
        important = ("Import only the sheet you want in the selected suite. Delete earlier imports of the same file first to "
                     "avoid duplicates.")
    rows = [
        (f"Azure DevOps Test Case Import Workbook: {feature}", None),
        ("Purpose", purpose),
        ("Import sheets", import_text),
        ("Required headers", "ID, Work Item Type, Title, Test Step, Step Action, Step Expected, Area Path, Assigned To, State "
                             "(Description is an extra column; untick it in the mapping screen if ADO rejects it)."
                             + (f" {', '.join(FIELD_HEADERS)} are this project's own Test Case fields; they map by name. "
                                f"The form shows {settings.PRECONDITION_FIELD} as {settings.PRECONDITION_LABEL}: in the mapping "
                                f"screen, map that column to {settings.PRECONDITION_FIELD} (there is no {settings.PRECONDITION_LABEL} "
                                f"in the list, and a column headed that way gets mapped to Revised Date)."
                                if settings.PRECONDITIONS_IN_FIELD else "")),
        ("New test cases", "ID is blank so ADO creates new test cases. Do not enter existing IDs unless you intend to update "
                           "those cases."),
        ("Assigned To", "Blank. Enter a valid ADO identity if your organization requires an assignee."),
        ("Layout", "Two kinds of rows per test case. Title row: Work Item Type, Title, Area Path, State, Description"
                   + (f", {', '.join(FIELD_HEADERS)}" if settings.PRECONDITIONS_IN_FIELD else "")
                   + ". Step rows beneath it: Test Step, Step Action, Step Expected only. Test Step, Step Action and Step "
                     "Expected must be on the same row."),
        ("Line breaks", "Description" + (", Pre Condition and Automation Comment are HTML fields" if settings.PRECONDITIONS_IN_FIELD else
                        " is an HTML field") + " in ADO, so their lines are separated by <br/> and &, < and > are written "
                        "as &amp;, &lt; and &gt;. ADO shows the original text on separate lines; leave the tags in place "
                        "if you edit this sheet."),
        ("Test steps", PRECONDITION_EXPLANATION if settings.PRECONDITIONS_IN_FIELD else
                       "Source pre-condition items are steps 1..n (one per step). The source Execution text follows: one step "
                       "per number when it is a numbered list, otherwise one step per sentence. The Expected Result sits on "
                       "the last step only. Source wording is unchanged."),
        ("Area Path", area_path),
        ("Iteration Path", iteration_path or "Not set: ADO files the test cases under the project's root iteration."),
        ("State", state),
        ("Important", important),
        ("Source mapping", SOURCE_MAPPING_WITH_FIELDS if settings.PRECONDITIONS_IN_FIELD else
                           "Title = the source description; Description = scenario ID, business requirement ID, scenario type, "
                           "author, automated flag and automation notes where the source has them, plus the section heading "
                           "and any other source columns (notes, comments...); Step Expected = source Expected Result."),
    ]
    if bilingual:
        rows.append(("English / French", "The source has one set of steps with the expected result in English and in French. The "
                                         "EN sheet(s) carry the English expected result and the FR sheet(s) the French one. The "
                                         "steps are the same in both because the source has no French steps."))
    if any(v.language for v in variants):
        rows.append(("Language tags", "A requirement has one suite, so the English and the French test cases go into the same "
                                      "suite: import the English sheet first, then the French one. Each test case is tagged "
                                      "English or French in the Tags column so they can be told apart and filtered."))
    if automation_column:
        rows.append(("Manual / automated", f"The source marks each case automated or not in its '{automation_column}' column, so "
                                           f"the cases are split into a Manual and an Automated sheet. Cases left blank or "
                                           f"unclear in that column are on the Manual sheet and are listed in the conversion "
                                           f"report. Import the sheet that belongs in the suite you are filling."))
    if has_images:
        rows.append(("Images", "Some source cells contain pictures, not text. Those cases are named in the Description and the "
                               "picture files are saved under attachments/ next to this workbook. Attach them in ADO after "
                               "importing (Expected Result pictures to the last step)."))
    for row in rows:
        ws.append(list(row))
    ws["A1"].font = Font(bold=True, size=14)
    for row_number in range(2, ws.max_row + 1):
        ws.cell(row_number, 1).font = Font(bold=True)
        ws.cell(row_number, 2).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(row_number, 1).alignment = Alignment(vertical="top")
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 120
