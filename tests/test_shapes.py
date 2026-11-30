"""Tests for naming a document that is not a test document, and for the columns that stay out of the Description.

The documents here are made up. They copy the SHAPE of four real workbooks that the licensing and LTC teams keep beside
their test cases -- a decision table, a blank data template, a record extract and a one-scenario charter -- because each
of those used to be refused with "no test sheet recognised", which reads like a fault in the tool.
"""
import os
import tempfile
import unittest

import openpyxl

import _paths  # noqa: F401
import fixtures
from converter import batch, shapes
from converter.headers import IGNORED_COLUMN, classify


def workbook(sheets):
    return openpyxl.load_workbook(fixtures.write_workbook(os.path.join(tempfile.mkdtemp(), "s.xlsx"), sheets))


class Shapes(unittest.TestCase):
    def test_a_decision_table_is_named_as_one(self):
        rows = [["", "Consent", "Term ended", "Notice exists", "Outcome"]]
        for i in range(8):
            rows.append([i + 1, "Yes", "No", "Yes", "The application lands in the review queue"])
        self.assertIn("decision table", shapes.describe(workbook({"Sheet1": rows})))

    def test_a_blank_data_template_is_named_as_one(self):
        rows = [["HOME_MASTER_NUM", "HOME_LEGAL_NAME", "OWNER_NAME", "CITY_NAME", "REGION_ID"],
                ["MZ0001", "Example Home", "Example Corp", "Toronto", "4"]]
        self.assertIn("data-entry template", shapes.describe(workbook({"Template": rows})))

    def test_a_record_extract_is_named_as_one(self):
        rows = [["RESIDENT_ID", "REQUEST_ID", "SUBMITTED_FLAG", "CREATED_BY", "CREATED_DATE"]]
        for i in range(60):
            rows.append([900000 + i, 700 + i, "Y", "SYSTEM", "18-03-28"])
        named = shapes.describe(workbook({"batch1": rows}))
        self.assertIn("table of data records", named)
        self.assertIn("60 rows", named)

    def test_one_scenario_written_as_prose_is_named_a_charter(self):
        rows = [["Complex scenario", "Test data", "Tester"],
                ["STEP 1) Create applications in every state, then " + "x" * 200],
                ["STEP 2) Make a sub-cycle active, then " + "y" * 200],
                ["STEP 3) Validate that only completed applications are cloned, " + "z" * 200]]
        named = shapes.describe(workbook({"Sheet1": rows}))
        self.assertIn("charter", named)
        self.assertIn("numbered prose steps", named)

    def test_a_tall_sheet_of_prose_is_not_called_one_scenario(self):
        """A defect export has thousands of long Description cells; it is a record set, not a charter."""
        rows = [["Defect ID", "Description", "Status", "Severity", "Priority", "Assigned To", "Detected By",
                 "Detection Date", "Subject", "Project", "Module", "Build"]]
        for i in range(80):
            rows.append([i, "The message under the password box is wrong. " + "w" * 200, "Open", "3-Medium", "2-High",
                         "someone", "someone else", "2021-01-01", "Sign in", "DEMO", "Login", "5.2.1"])
        named = shapes.describe(workbook({"Sheet1": rows}))
        self.assertIn("table of data records", named)
        self.assertNotIn("charter", named)

    def test_a_real_test_document_is_not_given_a_shape(self):
        """describe() is only ever asked about documents that were already refused, but it must not claim a test sheet."""
        sheets = {"Test Cases": [fixtures.HEADERS, fixtures.case(1), fixtures.case(2), fixtures.case(3),
                                 fixtures.case(4), fixtures.case(5), fixtures.case(6)]}
        self.assertIsNone(shapes.describe(workbook(sheets)))


class SkipMessage(unittest.TestCase):
    def setUp(self):
        self.source = tempfile.mkdtemp()
        self.imports = tempfile.mkdtemp()

    def test_the_skip_message_says_what_the_document_is(self):
        rows = [["", "Consent", "Term ended", "Notice exists", "Outcome"]]
        for i in range(8):
            rows.append([i + 1, "Yes", "No", "Yes", "The application lands in the review queue"])
        fixtures.write_workbook(os.path.join(self.source, "scenarios.xlsx"), {"Sheet1": rows})
        row = batch.convert_file("scenarios.xlsx", self.source, self.imports, dry_run=True)
        self.assertIn("not a test document", row.status)
        self.assertIn("decision table", row.status)
        self.assertNotIn("send this message and the document", row.status)   # not a bug to report

    def test_an_unrecognised_test_document_still_asks_for_a_bug_report(self):
        """A document with unfamiliar headers is a gap in the tool, and must keep saying so."""
        fixtures.write_workbook(os.path.join(self.source, "odd.xlsx"),
                                {"Cases": [["Widget", "Gizmo"], ["a", "b"], ["c", "d"]]})
        row = batch.convert_file("odd.xlsx", self.source, self.imports, dry_run=True)
        self.assertIn("no test sheet recognised", row.status)
        self.assertIn("send this message and the document", row.status)


class NewHeaderWordings(unittest.TestCase):
    def test_a_scenario_number_is_the_id_column(self):
        for header in ("Scenario#", "Scenario #", "Scenario No", "Scenario No.", "Case Number", "TC#"):
            self.assertEqual(classify(header), ("id", None), header)

    def test_test_steps_is_the_execution_column(self):
        for header in ("Test Steps", "Steps", "Test Step", "Steps / Validation", "Steps (EN)"):
            self.assertEqual(classify(header), ("exe", None), header)

    def test_the_import_workbooks_own_step_columns_are_not_the_execution_column(self):
        """'Step Action' and 'Step Expected' are what the converter WRITES; reading them back as steps would be wrong."""
        for header in ("Step Action", "Step Expected"):
            self.assertEqual(classify(header), (None, None), header)

    def test_a_bare_number_word_is_not_an_id(self):
        for header in ("Number", "No", "No."):
            self.assertEqual(classify(header), (None, None), header)


class ColumnsLeftOutOfTheDescription(unittest.TestCase):
    def test_evidence_of_a_past_run_is_left_out(self):
        for header in ("Pass/Fail", "Pass / Fail", "Tester", "Tester(optional)", "Defect", "Defects", "Date",
                       "Result", "Results", "Reviewed", "Reviewer"):
            self.assertTrue(IGNORED_COLUMN.match(header.lower()), header)

    def test_columns_that_describe_the_case_are_kept(self):
        for header in ("Module", "Module(s)", "Integration", "Comments", "Test Data/Application IDs.",
                       "Release", "Defect ID", "Creation Date(optional)"):
            self.assertFalse(IGNORED_COLUMN.match(header.lower()), header)
