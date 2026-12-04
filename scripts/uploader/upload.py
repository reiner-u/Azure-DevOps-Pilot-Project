"""One upload: a sheet of a reviewed import workbook into a test suite.

In order, and nothing is created until every check before it has passed:
  1. read the sheet (workbook.read_sheet)
  2. checks: every column with a value has a Test Case field of that name (the Dec 2 lesson: a column headed with a form
     label, "Pre Requisite", was mapped to Revised Date by the wizard); every Area and Iteration Path exists; the suite
     is in the plan
  3. the duplicate guard: each case has a key made from its document, sheet, scenario ID and title, kept in the Test Case
     field "Upload Key" when the project has one (else, as before Dec 3, in a tag of its own); a case whose key is already
     in Azure DevOps -- in the field or in an old tag -- is skipped, however the ledger disagrees
  4. per case: upload its pictures, create it (Assigned To left blank, as the Excel import leaves it), put each picture
     on its step, add it to the suite, write the ledger line, read it back and compare with the sheet

A dry run does 1-3 (2 and 3 only when there is a token) and reports what would be created.
"""
import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import Optional

from defects import ado

from . import steps_xml, workbook
from .testplans import TestPlans

UPLOAD_TAG = "tc-upload"
KEY_FIELD = "Upload Key"         # display name of the Test Case field that holds each case's key, when the project has it
HTML_TYPES = ("html",)


@dataclass
class CaseResult:
    row: int
    title: str
    status: str = ""                                   # would create / created / already in ADO / skipped / FAILED
    work_item_id: Optional[int] = None
    pictures: int = 0
    notes: list = field(default_factory=list)
    mismatches: list = field(default_factory=list)     # what read back differently from the sheet

    @property
    def failed(self):
        return self.status.startswith("FAILED") or bool(self.mismatches)


@dataclass
class Run:
    workbook: str
    sheet: str
    create: bool
    problems: list = field(default_factory=list)       # anything that stopped the run before a case was touched
    results: list = field(default_factory=list)
    notes: list = field(default_factory=list)          # about the run as a whole

    def count(self, status):
        return sum(1 for r in self.results if r.status.startswith(status))

    def summary(self):
        if self.problems:
            return "Stopped before anything was sent: " + " ".join(self.problems)
        verb = "created" if self.create else "would be created"
        parts = [f"{len(self.results)} test case(s) on {self.sheet}", f"{self.count('created' if self.create else 'would create')} {verb}"]
        if self.count("already"):
            parts.append(f"{self.count('already')} already in Azure DevOps")
        if self.count("skipped"):
            parts.append(f"{self.count('skipped')} skipped")
        failed = sum(1 for r in self.results if r.failed)
        if failed:
            parts.append(f"{failed} FAILED or read back differently")
        return ("" if self.create else "Dry run: ") + ", ".join(parts) + "."


def sheet_tags(case):
    """The tags the sheet gives a case (its Tags column, e.g. its language), as a list."""
    return [t.strip() for t in str(case.values.get("Tags") or "").split(";") if t.strip()]


def html_value(text):
    """A workbook cell for an HTML field. The converter writes these already escaped with <br/> plus a newline (for
    Excel); a cell somebody typed into by hand may have bare line breaks. Either way each line break becomes one <br/>."""
    text = str(text).replace("\r\n", "\n")
    text = re.sub(r"<br\s*/?>\n", "<br/>", text, flags=re.IGNORECASE)
    return text.replace("\n", "<br/>")


class Uploader:
    def __init__(self, session, ledger_path=None, progress=None):
        self.session = session
        self.api = TestPlans(session) if session is not None else None
        self.ledger_path = ledger_path
        self.progress = progress or (lambda *_: None)
        self._types = {}
        self.key_field = None          # reference name of the Upload Key field, once known (None: keys go in tags)

    # ----- checks -------------------------------------------------------------------------------------------------------
    def field_map(self, cases):
        """{header: (reference name, is html)} for every header that carries a value, and [problems]."""
        names = self.api.field_names()
        mapping, problems = {}, []
        for header in workbook.field_headers(cases):
            reference = workbook.SYSTEM_FIELDS.get(header) or names.get(header)
            if not reference:
                problems.append(f"The sheet has a {header!r} column, but a Test Case in this project has no field called "
                                f"that. Rename the column to the field's name (hover over the field on a test case to see "
                                f"it), or delete the column.")
                continue
            if reference not in self._types:
                self._types[reference] = "html" if reference == "System.Description" else self.api.field_type(reference)
            mapping[header] = (reference, self._types[reference] in HTML_TYPES)
        return mapping, problems

    def path_problems(self, cases):
        problems = []
        for header, kind in (("Area Path", "Areas"), ("Iteration Path", "Iterations")):
            for path in sorted({c.values[header] for c in cases if c.values.get(header)}):
                if not self.session.path_exists(kind, path):
                    problems.append(f"{header} {path!r} does not exist in Azure DevOps.")
        return problems

    # ----- one sheet --------------------------------------------------------------------------------------------------
    def run(self, path, sheet, plan_id, suite_id, create=False, verify=True):
        result = Run(os.path.basename(path), sheet, create)
        try:
            cases = workbook.read_sheet(path, sheet)
        except workbook.WorkbookError as e:
            result.problems.append(str(e) + ".")
            return result
        if not cases:
            result.problems.append(f"Sheet {sheet!r} has no test cases.")
            return result
        mapping, existing = {}, {}
        if self.session is not None and self.session.token:
            try:
                mapping, problems = self.field_map(cases)
                problems += self.path_problems(cases)
                if suite_id is not None and suite_id not in {s[0] for s in self.api.suites(plan_id)}:
                    problems.append(f"Suite {suite_id} is not in test plan {plan_id}.")
                if problems:
                    result.problems.extend(problems)
                    return result
                self.key_field = self.api.field_names().get(KEY_FIELD)
                existing = self.existing(cases)
                if not self.key_field:
                    result.notes.append(f"This project's Test Case has no {KEY_FIELD!r} field, so each test case gets a "
                                        f"tag of its own to recognise it by. Ask for the field to keep the tag list clean.")
            except ado.AdoError as e:
                result.problems.append(str(e))
                return result
        elif create:
            result.problems.append("No token: save one on the Connections tab (Work Items and Test Management, read & "
                                   "write).")
            return result
        for index, case in enumerate(cases, 1):
            outcome = self._one(case, mapping, existing, plan_id, suite_id, create, verify, path, sheet)
            result.results.append(outcome)
            self.progress(index, len(cases), outcome)
        return result

    def existing(self, cases):
        """{case key: work item id} of the cases already in Azure DevOps: by the Upload Key field when there is one, and
        by the tags used before it existed, so nothing uploaded either way is made twice."""
        found = {}
        if self.key_field:
            found.update(self.api.existing_values(self.key_field, [c.key for c in cases]))
        by_tag = self.api.existing_tags(c.tag for c in cases)
        for case in cases:
            if case.tag in by_tag:
                found.setdefault(case.key, by_tag[case.tag])
        return found

    def _one(self, case, mapping, existing, plan_id, suite_id, create, verify, path, sheet):
        outcome = CaseResult(case.row, case.title, pictures=len(case.pictures))
        for picture in case.missing_pictures:
            outcome.notes.append(f"picture named in the Description is not on disk: {picture.path}")
        if case.values.get("ID"):
            outcome.status = "skipped: it has an ID (the upload only creates new test cases)"
            return outcome
        if case.key in existing:
            outcome.status, outcome.work_item_id = "already in Azure DevOps", existing[case.key]
            return outcome
        if not case.steps:
            outcome.notes.append("no steps")
        if not create:
            outcome.status = "would create"
            return outcome
        try:
            work_item = self._create(case, mapping)
            outcome.work_item_id = work_item["id"]
            outcome.status = "created"
            self.api.add_to_suite(plan_id, suite_id, [outcome.work_item_id])
            self._write_ledger(case, outcome, path, sheet, plan_id, suite_id)
            if verify:
                outcome.mismatches = self.compare(case, mapping, self.api.read_test_case(outcome.work_item_id))
        except ado.AdoError as e:
            outcome.status = ("FAILED after it was created: " if outcome.work_item_id else "FAILED: ") + str(e)[:300]
        return outcome

    def _create(self, case, mapping):
        document = []
        for header, (reference, is_html) in mapping.items():
            value = case.values.get(header)
            if value in (None, "") or reference == "System.Tags":          # tags are merged below
                continue
            document.append(ado.add(f"/fields/{reference}", html_value(value) if is_html else str(value)))
        if "Assigned To" not in case.values:
            document.append(ado.add("/fields/System.AssignedTo", ""))     # else Azure DevOps assigns it to the uploader
        document.append(ado.add("/fields/Microsoft.VSTS.TCM.Steps", steps_xml.build(case.steps)))
        tags = [UPLOAD_TAG] + sheet_tags(case)
        if self.key_field:
            document.append(ado.add(f"/fields/{self.key_field}", case.key))
        else:
            tags.append(case.tag)
        document.append(ado.add("/fields/System.Tags", "; ".join(tags)))
        for picture in case.pictures:
            with open(picture.path, "rb") as fh:
                url = self.session.upload_attachment(os.path.basename(picture.path), fh.read())
            comment = f"[TestStep={steps_xml.step_id(picture.step)}]:" if picture.step else ""
            document.append(ado.attachment_relation(url, comment))
        work_item = self.api.create_test_case(document)
        if "Assigned To" not in case.values and (work_item.get("fields") or {}).get("System.AssignedTo"):
            self.api.update(work_item["id"], [ado.add("/fields/System.AssignedTo", "")])
        return work_item

    def compare(self, case, mapping, work_item):
        """What came back differently from the sheet ([] = identical). HTML fields are compared as text, because Azure
        DevOps stores <br/> as <br>; steps are compared one by one."""
        fields = work_item.get("fields") or {}
        found = []
        for header, (reference, is_html) in mapping.items():
            wanted = case.values.get(header)
            if wanted in (None, ""):
                continue
            if reference == "System.Tags":
                have = {t.strip().lower() for t in (fields.get(reference) or "").split(";")}
                missing = [t for t in sheet_tags(case) if t.lower() not in have]
                if missing:
                    found.append(f"Tags: {', '.join(missing)} did not read back")
                continue
            got = fields.get(reference)
            if isinstance(got, dict):                       # an identity comes back as an object
                got = got.get("uniqueName") or got.get("displayName")
            if is_html:
                same = steps_xml.plain_text(html_value(wanted)) == steps_xml.plain_text(got or "")
            else:
                same = str(wanted).strip() == str(got or "").strip()
            if not same:
                found.append(f"{header}: sent {str(wanted)[:80]!r}, read back {str(got)[:80]!r}")
        sent = [(a.strip(), (e or "").strip()) for a, e in case.steps]
        back = [(a.strip(), e.strip()) for a, e in steps_xml.parse(fields.get("Microsoft.VSTS.TCM.Steps"))]
        if sent != back:
            for number, pair in enumerate(zip(sent, back), 1):
                if pair[0] != pair[1]:
                    found.append(f"step {number}: sent {pair[0]!r}, read back {pair[1]!r}")
                    break
            if len(sent) != len(back):
                found.append(f"{len(sent)} steps sent, {len(back)} read back")
        attached = [r for r in work_item.get("relations") or [] if r.get("rel") == "AttachedFile"]
        if len(attached) < len(case.pictures):
            found.append(f"{len(case.pictures)} picture(s) sent, {len(attached)} attached")
        if "Assigned To" not in case.values and fields.get("System.AssignedTo"):
            found.append("Assigned To was meant to be blank")
        if self.key_field and fields.get(self.key_field) != case.key:
            found.append(f"{KEY_FIELD} did not read back, so a later upload would not recognise this case")
        return found

    def _write_ledger(self, case, outcome, path, sheet, plan_id, suite_id):
        if not self.ledger_path:
            return
        os.makedirs(os.path.dirname(self.ledger_path), exist_ok=True)
        with open(self.ledger_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"key": case.key, "work_item_id": outcome.work_item_id, "title": case.title,
                                 "workbook": os.path.basename(path), "sheet": sheet, "row": case.row,
                                 "plan": plan_id, "suite": suite_id,
                                 "at": time.strftime("%Y-%m-%dT%H:%M:%S")}) + "\n")

    # ----- every sheet of a workbook, a new suite each ----------------------------------------------------------------
    def suite_for_sheet(self, plan_id, parent_id, sheet, create):
        """The child suite named after the sheet under `parent_id`: found, created, or (dry run) None."""
        for suite_id, name, _depth, parent in self.api.suites(plan_id):
            if parent == parent_id and name == sheet:
                return suite_id
        return self.api.create_suite(plan_id, parent_id, sheet) if create else None
