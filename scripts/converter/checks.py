"""Review notes: the things a person should look at before importing.

The converter never silently guesses. Whatever it could not decide for you becomes a note in the report (and in the window's
Details box). Every check below looks at the cases of one Variant and returns one note, or None when everything is fine.

To add a check: write a function `_something(variant, context)` that returns a note string or None, and add it to CHECKS in
the position where its note should appear. Set `first_sheet_only=True` unless the problem would show up the same way in the
FR sheet of a bilingual document (those notes would only be repeated).
"""
import re
from collections import namedtuple

import openpyxl

from . import settings
from .steps import NOT_NUMBERED, NUMBERED, RENUMBERED, split_numbered
from .text import MAX_TITLE_LENGTH, list_for_note, short_id

# Phrases that mean a step relies on another case ("refer to the pre-conditions in 001"): an ADO case has to stand alone.
CROSS_REFERENCE = re.compile(r"\brefer(?:s|red)? to\b|\bsame as\b|\blisted in\b|\bsee (?:case|test|scenario|pre)", re.I)

# A test-data cell that carries a sign-in ("tester@yopmail.com / Passw0rd!") puts a password into the ADO Description,
# which everyone with access to the project can read. Whether that is acceptable is the team's call and not the tool's,
# so it is flagged for review and nothing is removed.
PASSWORD_WORD = re.compile(r"\b(password|passcode|passwd|pwd|credentials?)\b", re.I)
EMAIL = re.compile(r"[^\s/,;]+@[^\s/,;]+\.[a-z]{2,}", re.I)
# a run of 8+ characters holding both a letter and a digit, not part of an email or a word
SECRET_TOKEN = re.compile(r"(?<![\w@.])(?=[^\s]*[A-Za-z])(?=[^\s]*\d)[A-Za-z\d!@#$%^&*._-]{8,}(?![\w@.])")

Context = namedtuple("Context", "declared legacy")      # declared: case counts from the source's Total Testcases sheet


def _labels(cases, condition):
    """The review-note names of the cases for which `condition(case)` is true."""
    return [case.label for case in cases if condition(case)]


# ----- checks, one per kind of problem -----------------------------------------------------------------------------------
def _no_cases(v, ctx):
    if not v.cases:
        return f"{v.tag}: no test cases found"


def _count_differs_from_declared(v, ctx):
    key = v.tag if ctx.legacy else re.sub(r"[^a-z0-9]", "", v.src_sheet.lower())
    if key in ctx.declared and ctx.declared[key] != len(v.cases):
        return f"{v.tag}: the source's Total Testcases sheet says {ctx.declared[key]}, found {len(v.cases)}"


def _duplicate_ids(v, ctx):
    ids = [c.scenario_id for c in v.cases if c.scenario_id]
    duplicates = sorted({short_id(i) for i in ids if ids.count(i) > 1})
    if duplicates:
        return f"{v.tag}: duplicate scenario IDs {duplicates}"


def _blank_ids(v, ctx):
    rows = [f"row {c.row}" for c in v.cases if not c.scenario_id]
    if rows:
        return f"{v.tag}: blank test case ID {list_for_note(rows)} (imported with no ID line; check the source)"


def _expected_result_pictures(v, ctx):
    names = _labels(v.cases, lambda c: c.images)
    if names:
        return f"{v.tag}: expected result has a picture for {list_for_note(names)}; pictures saved to attachments/, attach by hand"


def _pictures_in_other_cells(v, ctx):
    named = [f"{c.label} ({'/'.join(sorted({column for column, _, _ in c.other_images}))})" for c in v.cases if c.other_images]
    if named:
        return (f"{v.tag}: picture(s) in another cell of the case's row {list_for_note(named)}; "
                f"saved to attachments/, attach by hand")


def _blank_expected_results(v, ctx):
    names = _labels(v.cases, lambda c: not c.expected and not c.images)
    if names:
        return f"{v.tag}: blank expected result {list_for_note(names)}"


def _angle_brackets(v, ctx):
    names = _labels(v.cases, lambda c: c.expected and re.search(r"[<>]", c.expected))
    if names:
        return f"{v.tag}: angle brackets in expected result {list_for_note(names)} (check they display in ADO)"


def _missing_requirement_ids(v, ctx):
    if v.cases and "br" in v.cases[0].fields_present:
        names = _labels(v.cases, lambda c: not c.requirement_id)
        if names:
            return f"{v.tag}: no business requirement ID {list_for_note(names)}"


def _long_titles(v, ctx):
    names = _labels(v.cases, lambda c: c.title_full)
    if names:
        return (f"{v.tag}: description over {MAX_TITLE_LENGTH} characters {list_for_note(names)}; the title was shortened to "
                f"fit ADO's limit and the full text is in the Description")


def _missing_titles(v, ctx):
    names = _labels(v.cases, lambda c: not c.title)
    if names:
        return f"{v.tag}: missing title {list_for_note(names)} (ADO will reject)"


def _joined_titles(v, ctx):
    names = _labels(v.cases, lambda c: c.title_was_joined)
    if names:
        return f"{v.tag}: title had line breaks, joined with spaces {list_for_note(names)}"


def _no_steps(v, ctx):
    names = _labels(v.cases, lambda c: not c.steps)
    if names:
        why = "empty execution" if settings.PRECONDITIONS_IN_FIELD else "empty pre-condition and execution"
        return f"{v.tag}: no steps ({why}) {list_for_note(names)}"


def _no_execution_steps(v, ctx):
    names = _labels(v.cases, lambda c: c.steps_placeholder)
    if names:
        return (f"{v.tag}: no execution steps in the source for {list_for_note(names)}; the pre-condition is in the Pre "
                f"Condition field and the expected result sits on a placeholder step that says so (write the real step "
                f"in ADO, or fix the source)")


def _expected_results_paired(v, ctx):
    names = _labels(v.cases, lambda c: c.expected_per_step)
    if names:
        return (f"{v.tag}: the expected result is a numbered list as long as the numbered steps for {list_for_note(names)}, "
                f"so item 1 is on step 1, item 2 on step 2 and so on. Check that each result belongs to its step: when the "
                f"numbered results are outcomes of the whole scenario instead, move them back to the last step in this "
                f"workbook before importing, or convert the document again with --results-on-last-step")


def _expected_results_do_not_match_steps(v, ctx):
    """A numbered result and numbered steps that do not pair up: left whole on the last step, as always."""
    if not (settings.PRECONDITIONS_IN_FIELD and settings.PAIR_EXPECTED_RESULTS):
        return None

    def mismatched(c):
        items = split_numbered(c.expected) if c.expected else None
        return (not c.expected_per_step and c.execution_numbering == NUMBERED and len(c.steps) >= 2
                and items is not None and len(items) >= 2)
    names = _labels(v.cases, mismatched)
    if names:
        return (f"{v.tag}: the expected result is numbered but has a different number of items than the steps for "
                f"{list_for_note(names)}; it is left whole on the last step (split it across the steps in ADO if the "
                f"items do belong to particular steps)")


def _automatable_is_not_automated(v, ctx):
    if not settings.PRECONDITIONS_IN_FIELD or not v.cases:
        return None
    if not v.cases[0].automated_label.lower().startswith("automatable"):
        return None
    marked = _labels(v.cases, lambda c: (c.automated or "").strip())
    if marked:
        return (f"{v.tag}: the source column is 'Automatable', which says a case could be automated, not that it is, so "
                f"the Automated field is No for every case and the source's answer is kept in the Description; set "
                f"Automated in ADO for the ones that really are automated")


def _precondition_split_by_line(v, ctx):
    if settings.PRECONDITIONS_IN_FIELD:
        return None                     # the pre-condition goes into its field whole, so nothing was split
    names = _labels(v.cases, lambda c: c.precondition_fell_back)
    if names:
        return (f"{v.tag}: pre-condition is not a clean 1..n numbered list; split by line instead "
                f"{list_for_note(names)} (check the steps)")


def _execution_renumbered(v, ctx):
    names = _labels(v.cases, lambda c: c.execution_numbering == RENUMBERED)
    if names:
        return (f"{v.tag}: Execution numbering is not a clean 1..n run (repeated or skipped number); split by line instead "
                f"{list_for_note(names)} (check the steps)")


def _execution_lines_without_numbers(v, ctx):
    names = _labels(v.cases, lambda c: c.execution_multiline)
    if names:
        return (f"{v.tag}: Execution has several lines but no numbering, split by sentence {list_for_note(names)} "
                f"(check the steps)")


def _execution_split_into_many_sentences(v, ctx):
    names = _labels(v.cases, lambda c: c.n_execution_steps > 3 and c.execution_numbering == NOT_NUMBERED)
    if names:
        return (f"{v.tag}: Execution split into more than 3 steps by sentence {list_for_note(names)} "
                f"(check the sentence splitting)")


def _has_credential(text):
    """True when a cell looks like it holds a sign-in rather than ordinary test data."""
    if PASSWORD_WORD.search(text):
        return True
    if not EMAIL.search(text):
        return False
    return bool(SECRET_TOKEN.search(EMAIL.sub(" ", text)))      # a password beside an address, not the address itself


def _looks_like_credentials(v, ctx):
    named = []
    for case in v.cases:
        columns = sorted({label for label, text in case.extras if _has_credential(text)})
        if columns:
            named.append(f"{case.label} ({'/'.join(columns)})")
    if named:
        return (f"{v.tag}: what looks like a sign-in (an address and a password) is copied into the Description for "
                f"{list_for_note(named)}; anyone with access to the ADO project can read a Description, so check with "
                f"the team before importing")


def _refers_to_another_case(v, ctx):
    # pre-conditions are where "refer to the pre-conditions in 001" usually sits, wherever they end up in ADO
    names = _labels(v.cases, lambda c: CROSS_REFERENCE.search(" ".join(c.precondition_steps + c.steps)))
    if names:
        return (f"{v.tag}: pre-condition/execution refers to another case {list_for_note(names)}; each ADO case stands alone, "
                f"so copy the detail in or link the cases")


# (check, first_sheet_only). The order here is the order of the notes in the report.
CHECKS = (
    (_no_cases, False),
    (_count_differs_from_declared, True),
    (_duplicate_ids, True),
    (_blank_ids, True),
    (_expected_result_pictures, False),
    (_pictures_in_other_cells, True),
    (_blank_expected_results, False),
    (_angle_brackets, False),
    (_missing_requirement_ids, True),
    (_long_titles, True),
    (_missing_titles, True),
    (_joined_titles, True),
    (_no_steps, True),
    (_no_execution_steps, True),
    (_expected_results_paired, False),
    (_expected_results_do_not_match_steps, False),
    (_automatable_is_not_automated, True),
    (_precondition_split_by_line, True),
    (_execution_renumbered, True),
    (_execution_lines_without_numbers, True),
    (_execution_split_into_many_sentences, True),
    (_refers_to_another_case, True),
    (_looks_like_credentials, True),
)


def review_notes(variants, declared, legacy, unanchored_total):
    """All review notes for a converted workbook, in report order."""
    context = Context(declared, legacy)
    notes = []
    for variant in variants:
        for check, first_sheet_only in CHECKS:
            if first_sheet_only and not variant.first:
                continue
            note = check(variant, context)
            if note:
                notes.append(note)
    notes += _english_french_comparison(variants, legacy)
    if unanchored_total:
        notes.append(f"{unanchored_total} picture(s) not anchored to any cell were NOT carried over")
    return notes


def _english_french_comparison(variants, legacy):
    """For the older EN / FR two-sheet layout: do both sheets describe the same cases?"""
    if not legacy:
        return []
    if len(variants) == 1:
        return ["only one of the EN / FR sheets was found"]
    if len(variants) != 2:
        return []
    english, french = variants[0].cases, variants[1].cases
    if len(english) != len(french):
        return [f"EN has {len(english)} cases but FR has {len(french)}"]
    differing = [en.label for en, fr in zip(english, french) if en.title != fr.title or len(en.steps) != len(fr.steps)]
    if differing:
        return [f"EN and FR differ in title or step count for {list_for_note(differing)}"]
    return []


def read_declared_counts(path):
    """Case counts claimed on the source's 'Total Testcases' sheet, e.g. {'EN': 21, 'FR': 21, 'schoolsearch': 22}.
    Reads the values Excel last calculated, so formulas such as =COUNTA(...) work when the file was saved by Excel."""
    counts = {}
    try:
        workbook = openpyxl.load_workbook(path, data_only=True)
    except Exception:
        return counts
    if "Total Testcases" not in workbook.sheetnames:
        return counts
    count_col = module_col = None
    for row in workbook["Total Testcases"].iter_rows(values_only=True):
        cells = [str(v).strip().lower() if v is not None else "" for v in row]
        if any(c.startswith("no. of test") for c in cells):
            count_col = next(i for i, c in enumerate(cells) if c.startswith("no. of test"))
            module_col = next((i for i, c in enumerate(cells) if c.startswith("module")), None)
            continue
        if count_col is not None and module_col is not None and row[module_col] \
                and str(row[module_col]).strip().lower() != "total":
            try:
                count = int(float(str(row[count_col])))
            except ValueError:
                continue
            language = re.search(r"(EN|FR)\s*$", str(row[module_col]).strip().upper())
            if language:
                counts[language.group(1)] = count
            counts[re.sub(r"[^a-z0-9]", "", str(row[module_col]).lower())] = count
    return counts
