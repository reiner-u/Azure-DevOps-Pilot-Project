"""Whole-document tests: build an import workbook from a made-up source and look at what comes out."""
import os
import tempfile
import unittest
import zipfile

import openpyxl

import _paths  # noqa: F401
import fixtures
from converter import area, settings
from converter.convert import convert
from converter.automation import AUTOMATED, MANUAL, UNMARKED, group_of
from converter.planning import NotATestDocument
from converter.writer import plain_lines

AREA = "Demo Project\\Demo Area"
COL_DESCRIPTION, COL_PRECONDITION, COL_AUTOMATED, COL_COMMENT = 9, 10, 11, 12      # columns of a title row


class ConvertCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        self.addCleanup(self._tmp.cleanup)

    def path(self, name):
        return os.path.join(self.dir, name)

    def build(self, source, name="out.xlsx", **options):
        """Convert `source`; returns (ConversionInfo, the finished workbook)."""
        out = self.path(name)
        info = convert(source, out, "Demo feature", area=AREA, **options)
        return info, openpyxl.load_workbook(out)

    @staticmethod
    def raw_title_rows(ws):
        """Title rows exactly as written (Description and Pre Condition as HTML)."""
        return [row for row in ws.iter_rows(min_row=2, values_only=True) if row[1] == "Test Case"]

    @classmethod
    def title_rows(cls, ws):
        """Title rows with Description and Pre Condition read back as plain text; HtmlFields checks the HTML itself."""
        html_columns = (COL_DESCRIPTION, COL_PRECONDITION) if settings.PRECONDITIONS_IN_FIELD else (COL_DESCRIPTION,)
        return [tuple(plain_lines(value) if index in html_columns and isinstance(value, str) else value
                      for index, value in enumerate(row)) for row in cls.raw_title_rows(ws)]

    @staticmethod
    def step_rows(ws):
        return [row for row in ws.iter_rows(min_row=2, values_only=True) if row[3] is not None]


class Layout(ConvertCase):
    def setUp(self):
        super().setUp()
        self.source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1), fixtures.case(2, exp="Second result"))
        self.info, self.wb = self.build(self.source)
        self.ws = self.wb["Import"]

    def test_sheets(self):
        self.assertEqual(self.wb.sheetnames, ["Read Me", "Import"])

    def test_header_row(self):
        headers = [c.value for c in self.ws[1]]
        self.assertEqual(headers, ["ID", "Work Item Type", "Title", "Test Step", "Step Action", "Step Expected", "Area Path",
                                   "Assigned To", "State", "Description", "Pre Condition", "Automated",
                                   "Automation Comment"])

    def test_the_pre_condition_column_uses_the_field_name_not_the_form_label(self):
        # Dec 2: the form relabelled Pre Condition as Pre Requisite. A column headed with the label was auto-mapped to
        # Revised Date on import, because the import matches field names and the field is still called Pre Condition.
        self.assertIn("Pre Condition", [c.value for c in self.ws[1]])
        self.assertNotIn(settings.PRECONDITION_LABEL, [c.value for c in self.ws[1]])
        notes = {row[0]: row[1] for row in self.wb["Read Me"].iter_rows(values_only=True)}
        self.assertIn("map that column to Pre Condition", notes["Required headers"])

    def test_title_row_carries_area_path_and_state(self):
        first = self.title_rows(self.ws)[0]
        self.assertEqual(first[2], "Sign in, variant 1")
        self.assertEqual(first[6], AREA)
        self.assertEqual(first[8], settings.STATE)
        self.assertIsNone(first[0])                     # ID stays blank so ADO creates new test cases

    def test_the_pre_condition_goes_into_its_own_field_one_item_per_line(self):
        self.assertEqual(self.title_rows(self.ws)[0][COL_PRECONDITION], "1. Open the sign-in page\n2. Have an active account")

    def test_the_steps_are_the_execution_steps_numbered_from_one(self):
        rows = self.step_rows(self.ws)[:3]
        self.assertEqual([r[3] for r in rows], [1, 2, 3])
        self.assertEqual([r[4] for r in rows], ["Enter the user name", "Enter the password", "Click Sign in"])

    def test_expected_result_sits_on_the_last_step_only(self):
        rows = self.step_rows(self.ws)[:3]
        self.assertEqual([r[5] for r in rows], [None, None, "The home page is shown"])

    def test_automated_is_no_and_there_is_no_automation_comment(self):
        first = self.title_rows(self.ws)[0]
        self.assertEqual((first[COL_AUTOMATED], first[COL_COMMENT]), ("No", None))

    def test_step_rows_leave_the_new_fields_empty(self):
        for row in self.step_rows(self.ws):
            self.assertEqual(row[COL_PRECONDITION:], (None, None, None))

    def test_second_case_follows_the_first(self):
        self.assertEqual(len(self.title_rows(self.ws)), 2)
        self.assertEqual(self.title_rows(self.ws)[1][2], "Sign in, variant 2")
        self.assertEqual(self.step_rows(self.ws)[-1][5], "Second result")

    def test_description_lists_where_the_case_came_from(self):
        description = self.title_rows(self.ws)[0][9]
        self.assertEqual(description.splitlines(), [
            "Source scenario ID: DEMO_Login_001", "Business requirement ID: BR_001", "Test scenario type: Manual",
            "Original author: A. Tester"])          # "Automated: No" is in its own field now

    def test_read_me_names_the_area_path_and_counts(self):
        text = "\n".join(str(c) for row in self.wb["Read Me"].iter_rows(values_only=True) for c in row if c)
        self.assertIn(AREA, text)
        self.assertIn("2 test cases (Import)", text)

    def test_info(self):
        self.assertEqual(self.info.sheets, ["Test Cases"])
        self.assertFalse(self.info.legacy)
        self.assertIn("Test Cases (header row 1)", self.info.column_map)


class StepSplittingInADocument(ConvertCase):
    def steps_of(self, **changes):
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1, **changes))
        _info, wb = self.build(source)
        return [r[4] for r in self.step_rows(wb["Import"])]

    def precondition_of(self, **changes):
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1, **changes))
        _info, wb = self.build(source)
        return self.title_rows(wb["Import"])[0][COL_PRECONDITION]

    def test_glued_numbers(self):
        self.assertEqual(self.steps_of(pre="1.Open the page 2.Log in", exe="1.Click Save"), ["Click Save"])
        self.assertEqual(self.precondition_of(pre="1.Open the page 2.Log in"), "1. Open the page\n2. Log in")

    def test_an_unnumbered_pre_condition_keeps_its_own_lines(self):
        self.assertEqual(self.precondition_of(pre="Have an account\n\nBe signed out  "), "Have an account\nBe signed out")

    def test_a_single_item_keeps_its_own_number_or_none(self):
        self.assertEqual(self.precondition_of(pre="1. Have an account"), "1. Have an account")
        self.assertEqual(self.precondition_of(pre="Have an account"), "Have an account")

    def test_no_pre_condition_leaves_the_field_empty(self):
        self.assertIsNone(self.precondition_of(pre=None))

    def test_pre_conditions_without_execution_steps_get_a_placeholder_for_the_expected_result(self):
        from converter.cases import NO_EXECUTION_STEP
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1, exe=None))
        info, wb = self.build(source)
        steps = self.step_rows(wb["Import"])
        self.assertEqual([(r[3], r[4], r[5]) for r in steps], [(1, NO_EXECUTION_STEP, "The home page is shown")])
        self.assertTrue(any("no execution steps in the source for ['001']" in n for n in info.notes), info.notes)

    def test_unnumbered_execution_is_split_by_sentence(self):
        self.assertEqual(self.steps_of(pre=None, exe="Click Save. Check the message."), ["Click Save.", "Check the message."])

    def test_no_precondition(self):
        self.assertEqual(self.steps_of(pre=None, exe="1. Click"), ["Click"])


class ReviewNotes(ConvertCase):
    def notes_for(self, *cases, **options):
        info, _wb = self.build(fixtures.simple_document(self.path("src.xlsx"), *cases), **options)
        return info.notes

    def assertNote(self, notes, fragment):
        self.assertTrue(any(fragment in n for n in notes), f"no note containing {fragment!r} in {notes}")

    def test_a_clean_document_has_no_notes(self):
        self.assertEqual(self.notes_for(fixtures.case(1), fixtures.case(2)), [])

    def test_blank_expected_result(self):
        self.assertNote(self.notes_for(fixtures.case(1, exp=None)), "blank expected result ['001']")

    def test_duplicate_ids(self):
        notes = self.notes_for(fixtures.case(1), fixtures.case(2, id="DEMO_Login_001"))
        self.assertNote(notes, "duplicate scenario IDs ['001']")

    def test_blank_id_is_named_by_row(self):
        self.assertNote(self.notes_for(fixtures.case(1, id=None)), "blank test case ID ['row 2']")

    def test_angle_brackets(self):
        self.assertNote(self.notes_for(fixtures.case(1, exp="Shows <name>")), "angle brackets in expected result ['001']")

    def test_missing_requirement_id(self):
        self.assertNote(self.notes_for(fixtures.case(1, br=None)), "no business requirement ID ['001']")

    def test_long_title_is_shortened_and_the_full_text_kept(self):
        long_title = "Sign in with a very long description " * 6
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1, title=long_title))
        info, wb = self.build(source)
        row = self.title_rows(wb["Import"])[0]
        self.assertLessEqual(len(row[2]), 128)
        self.assertTrue(row[2].endswith("..."))
        self.assertIn("Full source description: " + long_title.strip(), row[9])
        self.assertTrue(any("description over 128 characters ['001']" in n for n in info.notes))

    def test_an_unnumbered_precondition_is_not_flagged_because_it_goes_in_whole(self):
        notes = self.notes_for(fixtures.case(1, pre="Have an account\nBe signed out"))
        self.assertFalse(any("not a clean 1..n numbered list" in n for n in notes), notes)

    def test_cross_reference_between_cases(self):
        self.assertNote(self.notes_for(fixtures.case(2, pre="1. Refer to the pre-conditions in 001")),
                        "refers to another case ['002']")

    def test_many_sentences_in_execution(self):
        self.assertNote(self.notes_for(fixtures.case(1, exe="One. Two. Three. Four.")),
                        "Execution split into more than 3 steps by sentence ['001']")

    def test_case_with_no_steps(self):
        self.assertNote(self.notes_for(fixtures.case(1, pre=None, exe=None)), "no steps")


class UnusualDocuments(ConvertCase):
    def test_misspelled_headers_are_read_and_reported(self):
        headers = list(fixtures.HEADERS)
        headers[3], headers[4] = "Pre-conditon", "Excution"
        source = fixtures.write_workbook(self.path("src.xlsx"), {"Cases": [headers, fixtures.case(1)]})
        info, wb = self.build(source)
        self.assertEqual(len(self.step_rows(wb["Import"])), 3)          # the execution steps
        self.assertTrue(self.title_rows(wb["Import"])[0][COL_PRECONDITION])   # the misspelled column was still read
        self.assertTrue(any("'Pre-conditon' looks misspelled" in n for n in info.notes))
        self.assertTrue(any("'Excution' looks misspelled" in n for n in info.notes))

    def test_section_heading_rows_go_into_the_description(self):
        # a heading is a row with only column A filled; column A must not be the ID column, so add a Subject column first
        rows = [["Subject"] + fixtures.HEADERS, ["Page fields"], ["Login"] + fixtures.case(1), ["Buttons"],
                ["Login"] + fixtures.case(2)]
        info, wb = self.build(fixtures.write_workbook(self.path("src.xlsx"), {"Cases": rows}))
        titles = self.title_rows(wb["Import"])
        self.assertIn("Section: Page fields", titles[0][9])
        self.assertIn("Section: Buttons", titles[1][9])
        self.assertEqual(len(titles), 2)

    def test_unknown_columns_are_copied_into_the_description(self):
        rows = [fixtures.HEADERS + ["Comments", "Reviewed By"], fixtures.case(1) + ["Check on mobile too", "R. Viewer"]]
        info, wb = self.build(fixtures.write_workbook(self.path("src.xlsx"), {"Cases": rows}))
        description = self.title_rows(wb["Import"])[0][9]
        self.assertIn("Comments: Check on mobile too", description)
        self.assertNotIn("R. Viewer", description)
        self.assertTrue(any("column(s) not carried over: ['Reviewed By']" in n for n in info.notes))

    def test_a_case_without_a_requirement_column_has_no_such_line(self):
        headers = [h for h in fixtures.HEADERS if h != "Business Requirement ID"]
        row = [v for h, v in zip(fixtures.HEADERS, fixtures.case(1)) if h != "Business Requirement ID"]
        info, wb = self.build(fixtures.write_workbook(self.path("src.xlsx"), {"Cases": [headers, row]}))
        self.assertNotIn("Business requirement ID", self.title_rows(wb["Import"])[0][9])
        self.assertTrue(any("no business requirement ID column" in n for n in info.notes))

    def test_version_history_and_hidden_sheets_are_not_imported(self):
        sheets = {"Version History": [["Version", "Date"], ["1", "2026"]], "Cases": [fixtures.HEADERS, fixtures.case(1)],
                  "Old": [fixtures.HEADERS, fixtures.case(9)]}
        source = fixtures.write_workbook(self.path("src.xlsx"), sheets, hidden=("Old",))
        info, wb = self.build(source)
        self.assertEqual(wb.sheetnames, ["Read Me", "Import"])
        self.assertTrue(any("hidden sheet 'Old'" in n for n in info.notes))

    def test_two_test_sheets_give_two_import_sheets(self):
        sheets = {"Login": [fixtures.HEADERS, fixtures.case(1)], "Logout": [fixtures.HEADERS, fixtures.case(2)]}
        _info, wb = self.build(fixtures.write_workbook(self.path("src.xlsx"), sheets))
        self.assertEqual(wb.sheetnames, ["Read Me", "Login Import", "Logout Import"])

    def test_a_document_with_no_test_sheet_is_refused_with_a_helpful_message(self):
        source = fixtures.write_workbook(self.path("src.xlsx"), {"Notes": [["Name", "Comment"], ["a", "b"]]})
        with self.assertRaises(NotATestDocument) as caught:
            self.build(source)
        self.assertIn("no test sheet recognised", str(caught.exception))
        self.assertIn("'Notes'", str(caught.exception))


class Languages(ConvertCase):
    def test_en_and_fr_sheets(self):
        sheets = {"EN": [fixtures.HEADERS, fixtures.case(1)], "FR": [fixtures.HEADERS, fixtures.case(1, exp="La page")]}
        info, wb = self.build(fixtures.write_workbook(self.path("src.xlsx"), sheets))
        self.assertEqual(wb.sheetnames, ["Read Me", "EN Import", "FR Import"])
        self.assertTrue(info.legacy)
        self.assertEqual(self.step_rows(wb["FR Import"])[-1][5], "La page")

    def test_one_sheet_with_english_and_french_expected_results(self):
        headers = list(fixtures.HEADERS)
        headers[5] = "Expected Result (EN)"
        headers.append("Expected Result (FR)")
        rows = [headers, fixtures.case(1) + ["La page d'accueil"]]
        info, wb = self.build(fixtures.write_workbook(self.path("src.xlsx"), {"Cases": rows}))
        self.assertEqual(wb.sheetnames, ["Read Me", "EN Import", "FR Import"])
        self.assertEqual(self.step_rows(wb["EN Import"])[-1][5], "The home page is shown")
        self.assertEqual(self.step_rows(wb["FR Import"])[-1][5], "La page d'accueil")
        self.assertIn("Expected result language: French", self.title_rows(wb["FR Import"])[0][9])
        self.assertEqual(len([r for r in self.step_rows(wb["EN Import"])]), len(self.step_rows(wb["FR Import"])))

    def test_an_empty_french_column_gives_only_one_sheet(self):
        headers = list(fixtures.HEADERS) + ["Expected Result (FR)"]
        headers[5] = "Expected Result (EN)"
        rows = [headers, fixtures.case(1) + [None]]
        info, wb = self.build(fixtures.write_workbook(self.path("src.xlsx"), {"Cases": rows}))
        self.assertEqual(wb.sheetnames, ["Read Me", "Import"])
        self.assertTrue(any("French expected-result column is empty" in n for n in info.notes))


class LanguageTags(ConvertCase):
    """Dec 4: a requirement has one suite, so English and French cases share it and are told apart by a tag (Vandhana's
    names, English and French). Only bilingual documents get the Tags column."""

    def bilingual(self, *cases, auto_values=None):
        headers = list(fixtures.HEADERS)
        headers[5] = "Expected Result (EN)"
        headers.append("Expected Result (FR)")
        rows = [headers] + [list(c) + [f"Résultat {i}"] for i, c in enumerate(cases or [fixtures.case(1)], 1)]
        return fixtures.write_workbook(self.path("src.xlsx"), {"Cases": rows})

    @staticmethod
    def column(ws, name):
        return [c.value for c in ws[1]].index(name)

    def test_each_case_is_tagged_with_its_language(self):
        _info, wb = self.build(self.bilingual(fixtures.case(1), fixtures.case(2)))
        for sheet, language in (("EN Import", "English"), ("FR Import", "French")):
            col = self.column(wb[sheet], "Tags")
            self.assertEqual([r[col] for r in self.title_rows(wb[sheet])], [language, language])
            self.assertTrue(all(r[col] is None for r in self.step_rows(wb[sheet])))

    def test_the_older_en_and_fr_sheets_are_tagged_too(self):
        sheets = {"EN": [fixtures.HEADERS, fixtures.case(1)], "FR": [fixtures.HEADERS, fixtures.case(1, exp="La page")]}
        _info, wb = self.build(fixtures.write_workbook(self.path("src.xlsx"), sheets))
        self.assertEqual(self.title_rows(wb["FR Import"])[0][self.column(wb["FR Import"], "Tags")], "French")

    def test_a_one_language_document_has_no_tags_column(self):
        _info, wb = self.build(fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1)))
        self.assertNotIn("Tags", [c.value for c in wb["Import"][1]])

    def test_the_manual_and_automated_sheets_keep_the_language(self):
        _info, wb = self.build(self.bilingual(fixtures.case(1, auto="No"), fixtures.case(2, auto="Yes")))
        self.assertEqual(wb.sheetnames, ["Read Me", "EN Manual", "EN Automated", "FR Manual", "FR Automated"])
        for sheet in wb.sheetnames[1:]:
            want = "English" if sheet.startswith("EN") else "French"
            self.assertEqual(self.title_rows(wb[sheet])[0][self.column(wb[sheet], "Tags")], want, sheet)

    def test_tags_sit_before_the_iteration_path(self):
        _info, wb = self.build(self.bilingual(), iteration="Demo Project\\Sprint 1")
        headers = [c.value for c in wb["EN Import"][1]]
        self.assertEqual(headers[-2:], ["Tags", "Iteration Path"])

    def test_the_read_me_says_how_to_import_them(self):
        _info, wb = self.build(self.bilingual())
        notes = {row[0]: row[1] for row in wb["Read Me"].iter_rows(values_only=True)}
        self.assertIn("import the English sheet first", notes["Language tags"])


class Pictures(ConvertCase):
    def test_a_picture_in_the_expected_result_cell_is_saved_and_named(self):
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1, exp=None), fixtures.case(2))
        fixtures.add_picture(source, row0=1, col0=5)          # case 1's Expected Result cell
        info, wb = self.build(source)
        description = self.title_rows(wb["Import"])[0][9]
        self.assertIn("Expected result image: attachments/out/Test_Cases_DEMO_Login_001.png", description)
        self.assertIn("a picture here instead of text", description)
        with open(self.path("attachments/out/Test_Cases_DEMO_Login_001.png"), "rb") as fh:
            self.assertEqual(fh.read(), fixtures.TINY_PNG)
        self.assertTrue(any("expected result has a picture for ['001']" in n for n in info.notes))
        self.assertFalse(any("blank expected result" in n for n in info.notes))

    def test_a_picture_in_another_cell_is_named_after_that_column(self):
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1))
        fixtures.add_picture(source, row0=1, col0=4)          # the Execution cell
        info, wb = self.build(source)
        self.assertIn("Picture in the Execution cell: attachments/out/Test_Cases_DEMO_Login_001_execution.png",
                      self.title_rows(wb["Import"])[0][9])

    def test_a_picture_on_a_row_without_a_case_is_reported(self):
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1))
        fixtures.add_picture(source, row0=20, col0=5)
        info, _wb = self.build(source)
        self.assertTrue(any("picture(s) sit on rows with no test case and were NOT carried over" in n for n in info.notes))


class SensitivityLabel(ConvertCase):
    def test_the_label_of_the_source_is_copied(self):
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1))
        fixtures.add_label(source)
        info, _wb = self.build(source)
        self.assertTrue(info.label)
        with zipfile.ZipFile(self.path("out.xlsx")) as z:
            self.assertEqual(z.read("docMetadata/LabelInfo.xml"), fixtures.LABEL_XML)
            self.assertIn(b"LabelInfo.xml", z.read("[Content_Types].xml"))
            self.assertIn(b"LabelInfo.xml", z.read("_rels/.rels"))

    def test_a_workbook_that_opens_in_openpyxl_after_labelling(self):
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1))
        fixtures.add_label(source)
        self.build(source)
        self.assertEqual(openpyxl.load_workbook(self.path("out.xlsx")).sheetnames, ["Read Me", "Import"])


class ManualAndAutomated(ConvertCase):
    """The optional "Automated (Yes or No)" column splits a sheet into a Manual and an Automated import sheet."""

    def test_which_values_count_as_automated(self):
        for value in ("Yes", "yes", " YES ", "Y", "yes, partially", "Yes partially", "automated", "true"):
            self.assertEqual(group_of(value), AUTOMATED, value)
        for value in ("No", "no", "N", "manual", "Not yet", "false"):
            self.assertEqual(group_of(value), MANUAL, value)
        for value in (None, "", "   ", "N/A", "n/a", "TBD", "?", "-", "duplicate", "45/53", "Not applicable"):
            self.assertEqual(group_of(value), UNMARKED, repr(value))

    def test_a_mixed_sheet_gives_a_manual_and_an_automated_sheet(self):
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1, auto="No"),
                                          fixtures.case(2, auto="Yes"), fixtures.case(3, auto="Yes"))
        info, wb = self.build(source)
        self.assertEqual(wb.sheetnames, ["Read Me", "Manual Import", "Automated Import"])
        self.assertEqual(len(self.title_rows(wb["Manual Import"])), 1)
        self.assertEqual(len(self.title_rows(wb["Automated Import"])), 2)
        self.assertEqual(self.title_rows(wb["Manual Import"])[0][COL_AUTOMATED], "No")
        self.assertEqual([row[COL_AUTOMATED] for row in self.title_rows(wb["Automated Import"])], ["Yes", "Yes"])
        self.assertNotIn("Automated:", self.title_rows(wb["Automated Import"])[0][COL_DESCRIPTION])   # the field says it
        self.assertTrue(any("split by the 'Automated' column" in n for n in info.notes), info.notes)

    def test_cases_keep_their_source_order_within_each_sheet(self):
        cases = [fixtures.case(n, auto="Yes" if n % 2 else "No") for n in range(1, 7)]
        _info, wb = self.build(fixtures.simple_document(self.path("src.xlsx"), *cases))
        self.assertEqual([row[2] for row in self.title_rows(wb["Manual Import"])],
                         ["Sign in, variant 2", "Sign in, variant 4", "Sign in, variant 6"])
        self.assertEqual([row[2] for row in self.title_rows(wb["Automated Import"])],
                         ["Sign in, variant 1", "Sign in, variant 3", "Sign in, variant 5"])

    def test_a_partially_automated_case_counts_as_automated(self):
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1, auto="No"),
                                          fixtures.case(2, auto="Yes, partially"))
        _info, wb = self.build(source)
        self.assertEqual([row[2] for row in self.title_rows(wb["Automated Import"])], ["Sign in, variant 2"])
        row = self.title_rows(wb["Automated Import"])[0]
        self.assertEqual(row[COL_AUTOMATED], "Yes")
        self.assertIn("Automated in the source: Yes, partially", row[COL_DESCRIPTION])     # what the Yes/No field cannot say

    def test_a_blank_or_unclear_value_goes_to_the_manual_sheet_and_is_named(self):
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1, auto="Yes"),
                                          fixtures.case(2, auto=None), fixtures.case(3, auto="duplicate"))
        info, wb = self.build(source)
        self.assertEqual(len(self.title_rows(wb["Manual Import"])), 2)
        note = next(n for n in info.notes if "split by" in n)
        self.assertIn("blank or unclear value", note)
        self.assertIn("['002', '003']", note)

    def test_an_all_manual_document_is_not_split_and_gets_no_note(self):
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1), fixtures.case(2))
        info, wb = self.build(source)
        self.assertEqual(wb.sheetnames, ["Read Me", "Import"])
        self.assertEqual(info.notes, [])

    def test_an_all_automated_document_is_not_split_but_says_so(self):
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1, auto="Yes"))
        info, wb = self.build(source)
        self.assertEqual(wb.sheetnames, ["Read Me", "Import"])
        self.assertTrue(any("every case is marked automated" in n for n in info.notes), info.notes)

    def test_an_all_blank_column_is_not_split_but_says_so(self):
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1, auto=None), fixtures.case(2, auto=None))
        info, wb = self.build(source)
        self.assertEqual(wb.sheetnames, ["Read Me", "Import"])
        self.assertTrue(any("blank or unclear for all 2 case(s)" in n for n in info.notes), info.notes)

    def test_a_document_without_the_column_is_untouched(self):
        headers = fixtures.HEADERS[:-1]
        rows = [headers, fixtures.case(1)[:-1], fixtures.case(2)[:-1]]
        info, wb = self.build(fixtures.write_workbook(self.path("src.xlsx"), {"Test Cases": rows}))
        self.assertEqual(wb.sheetnames, ["Read Me", "Import"])
        self.assertFalse([n for n in info.notes if "automated" in n and "no Automated column" not in n], info.notes)

    def test_en_and_fr_sheets_are_each_split(self):
        sheets = {"EN": [fixtures.HEADERS, fixtures.case(1, auto="No"), fixtures.case(2, auto="Yes")],
                  "FR": [fixtures.HEADERS, fixtures.case(1, auto="No", exp="La page"),
                         fixtures.case(2, auto="Yes", exp="La page")]}
        _info, wb = self.build(fixtures.write_workbook(self.path("src.xlsx"), sheets))
        self.assertEqual(wb.sheetnames, ["Read Me", "EN Manual", "EN Automated", "FR Manual", "FR Automated"])
        self.assertEqual(len(self.title_rows(wb["FR Automated"])), 1)

    def test_a_bilingual_sheet_is_split_in_both_languages(self):
        headers = list(fixtures.HEADERS)
        headers[5] = "Expected Result (EN)"
        headers.append("Expected Result (FR)")
        rows = [headers, fixtures.case(1, auto="No") + ["La page"], fixtures.case(2, auto="Yes") + ["La page"]]
        _info, wb = self.build(fixtures.write_workbook(self.path("src.xlsx"), {"Cases": rows}))
        self.assertEqual(wb.sheetnames, ["Read Me", "EN Manual", "EN Automated", "FR Manual", "FR Automated"])
        self.assertEqual(self.step_rows(wb["FR Automated"])[-1][5], "La page")

    def test_two_test_sheets_are_named_after_their_sheet(self):
        sheets = {"Page fields": [fixtures.HEADERS, fixtures.case(1, auto="No"), fixtures.case(2, auto="Yes")],
                  "Navigation": [fixtures.HEADERS, fixtures.case(3, auto="No"), fixtures.case(4, auto="Yes")]}
        _info, wb = self.build(fixtures.write_workbook(self.path("src.xlsx"), sheets))
        self.assertEqual(wb.sheetnames, ["Read Me", "Page fields Manual", "Page fields Automated",
                                         "Navigation Manual", "Navigation Automated"])

    def test_the_read_me_explains_the_split_and_names_the_column(self):
        headers = list(fixtures.HEADERS)
        headers[-1] = "Automatable (Yes or No)"
        rows = [headers, fixtures.case(1, auto="No"), fixtures.case(2, auto="Yes")]
        _info, wb = self.build(fixtures.write_workbook(self.path("src.xlsx"), {"Test Cases": rows}))
        read_me = {row[0]: row[1] for row in wb["Read Me"].iter_rows(values_only=True)}
        self.assertIn("Automatable (Yes or No)", read_me["Manual / automated"])
        self.assertIn("1 test cases (Manual Import) / 1 test cases (Automated Import)", read_me["Import sheets"])

    def test_a_picture_on_an_automated_case_still_lands_in_attachments(self):
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1, auto="No"),
                                          fixtures.case(2, auto="Yes", exp=None))
        fixtures.add_picture(source, 2, 5)
        _info, wb = self.build(source)
        description = self.title_rows(wb["Automated Import"])[0][9]
        self.assertIn("attachments/out/Test_Cases_DEMO_Login_002.png", description)
        self.assertTrue(os.path.exists(self.path("attachments/out/Test_Cases_DEMO_Login_002.png")))


class DryRun(ConvertCase):
    def test_a_dry_run_analyses_but_writes_nothing(self):
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1, exp=None))
        info = convert(source, self.path("out.xlsx"), "Demo feature", dry_run=True, area=AREA)
        self.assertFalse(os.path.exists(self.path("out.xlsx")))
        self.assertTrue(any("blank expected result" in n for n in info.notes))
        self.assertIsNone(info.label)


if __name__ == "__main__":
    unittest.main()


class CredentialsInTestData(unittest.TestCase):
    """A test-data column that holds a sign-in puts a password in the ADO Description, where the whole project can read
    it. The converter never removes it; it says so in the report and leaves the decision to the team."""

    def convert_with(self, test_data):
        headers = fixtures.HEADERS + ["Test Data"]
        rows = [headers, fixtures.case(1) + [test_data]]
        source = fixtures.write_workbook(os.path.join(tempfile.mkdtemp(), "d.xlsx"), {"Test Cases": rows})
        return convert(source, os.path.join(tempfile.mkdtemp(), "o.xlsx"), "Demo", None, False, area.DEFAULT)

    def assertFlagged(self, test_data, flagged=True):
        notes = " ".join(self.convert_with(test_data).notes)
        self.assertEqual("looks like a sign-in" in notes, flagged, test_data)

    def test_an_address_and_a_password_are_flagged(self):
        self.assertFlagged("tester@yopmail.com/Demo@1234")
        self.assertFlagged("user: tester@yopmail.com password: Demo@1234")
        self.assertFlagged("Password: hunter2000")

    def test_ordinary_test_data_is_not_flagged(self):
        self.assertFlagged("Resident : 994632", flagged=False)
        self.assertFlagged("Application: 889531", flagged=False)
        self.assertFlagged("ask jane.doe@ontario.ca for access", flagged=False)
        self.assertFlagged("see https://qa.example.com/path", flagged=False)

    def test_the_value_is_still_carried_into_the_description(self):
        """Flagging it must not quietly drop it: the case would then be missing its test data."""
        info = self.convert_with("tester@yopmail.com/Demo@1234")
        descriptions = [case.extras for variant in info.variants for case in variant.cases]
        self.assertIn(("Test Data", "tester@yopmail.com/Demo@1234"), descriptions[0])


class TheNewAutomationFields(ConvertCase):
    """ADO's Test Case form gained Automated (Yes/No, default No) and Automation Comment (Dec 2026)."""

    def build_with(self, header_changes=None, extra_column=None, *cases):
        headers = [header_changes.get(h, h) for h in fixtures.HEADERS] if header_changes else list(fixtures.HEADERS)
        rows = [headers + ([extra_column[0]] if extra_column else [])]
        for index, case in enumerate(cases):
            rows.append(case + ([extra_column[1][index]] if extra_column else []))
        return self.build(fixtures.write_workbook(self.path("src.xlsx"), {"Test Cases": rows}))

    def test_a_blank_or_unclear_value_is_no_and_its_wording_is_kept(self):
        _info, wb = self.build_with(None, None, fixtures.case(1, auto="Yes"), fixtures.case(2, auto=None),
                                    fixtures.case(3, auto="duplicate"))
        manual = self.title_rows(wb["Manual Import"])
        self.assertEqual([row[COL_AUTOMATED] for row in manual], ["No", "No"])
        self.assertIn("Automated in the source: (blank)", manual[0][COL_DESCRIPTION])
        self.assertIn("Automated in the source: duplicate", manual[1][COL_DESCRIPTION])

    def test_without_an_automated_column_every_case_is_no(self):
        headers = [h for h in fixtures.HEADERS if h != "Automated"]
        rows = [headers, fixtures.case(1)[:-1]]
        _info, wb = self.build(fixtures.write_workbook(self.path("src.xlsx"), {"Test Cases": rows}))
        self.assertEqual(self.title_rows(wb["Import"])[0][COL_AUTOMATED], "No")

    def test_an_automatable_column_is_never_read_as_automated(self):
        """'Automatable' says a case could be automated. The manual team skips anything marked Automated, so reading
        'Automatable: Yes' as Yes would leave tests that nobody runs."""
        info, wb = self.build_with({"Automated": "Automatable"}, None, fixtures.case(1, auto="Yes"),
                                   fixtures.case(2, auto="No"))
        rows = [row for name in wb.sheetnames[1:] for row in self.title_rows(wb[name])]
        self.assertEqual({row[COL_AUTOMATED] for row in rows}, {"No"})
        self.assertTrue(any("Automatable: Yes" in (row[COL_DESCRIPTION] or "") or "Automatable in the source: Yes" in
                            (row[COL_DESCRIPTION] or "") for row in rows))
        self.assertTrue(any("could be automated, not that it is" in n for n in info.notes), info.notes)

    def test_automation_notes_go_to_the_automation_comment_field(self):
        _info, wb = self.build_with(None, ("Automation Notes", ["Runs nightly", None]), fixtures.case(1, auto="Yes"),
                                    fixtures.case(2, auto="Yes"))
        rows = self.title_rows(wb["Import"])
        self.assertEqual([row[COL_COMMENT] for row in rows], ["Runs nightly", None])
        self.assertNotIn("Automation notes", rows[0][COL_DESCRIPTION])

    def test_the_automation_comment_is_html_like_the_other_free_text_fields(self):
        _info, wb = self.build_with(None, ("Automation Notes", ["Nightly & weekly\nin <QA>", None]),
                                    fixtures.case(1, auto="Yes"), fixtures.case(2, auto="Yes"))
        self.assertEqual(self.raw_title_rows(wb["Import"])[0][COL_COMMENT], "Nightly &amp; weekly<br/>\nin &lt;QA&gt;")


class HtmlFields(ConvertCase):
    """Description and Pre Condition are HTML fields in ADO: the Dec 2 import probe showed plain line breaks collapse there."""

    def first_title_row(self, *cases):
        _info, wb = self.build(fixtures.simple_document(self.path("src.xlsx"), *cases))
        return self.raw_title_rows(wb["Import"])[0], wb

    def test_pre_condition_lines_are_separated_by_br(self):
        row, _wb = self.first_title_row(fixtures.case(1))
        self.assertEqual(row[COL_PRECONDITION], "1. Open the sign-in page<br/>\n2. Have an active account")

    def test_description_lines_are_separated_by_br(self):
        row, _wb = self.first_title_row(fixtures.case(1))
        self.assertEqual(row[COL_DESCRIPTION].split("<br/>\n"), [
            "Source scenario ID: DEMO_Login_001", "Business requirement ID: BR_001", "Test scenario type: Manual",
            "Original author: A. Tester"])

    def test_angle_brackets_and_ampersands_are_escaped_so_they_survive(self):
        row, _wb = self.first_title_row(fixtures.case(1, pre="Answer < randomized question > & save",
                                                      author="Smith & Co <QA>", title="Fees & charges <draft>"))
        self.assertEqual(row[COL_PRECONDITION], "Answer &lt; randomized question &gt; &amp; save")
        self.assertIn("Original author: Smith &amp; Co &lt;QA&gt;", row[COL_DESCRIPTION])
        self.assertEqual(row[2], "Fees & charges <draft>")          # the Title is a plain field: written as it is

    def test_steps_and_expected_results_are_written_as_they_are(self):
        _info, wb = self.build(fixtures.simple_document(self.path("src.xlsx"),
                                                        fixtures.case(1, exe="Pick <option A> & continue", exp="A & B")))
        step = self.step_rows(wb["Import"])[-1]
        self.assertEqual((step[4], step[5]), ("Pick <option A> & continue", "A & B"))

    def test_a_one_line_field_has_no_tags(self):
        row, _wb = self.first_title_row(fixtures.case(1, pre="Have an account"))
        self.assertEqual(row[COL_PRECONDITION], "Have an account")

    def test_the_text_comes_back_unchanged(self):
        text = "A & B\n< randomized question >\nalready &amp; escaped\n<br/> as text"
        from converter.writer import html_lines
        self.assertEqual(plain_lines(html_lines(text)), text)
        self.assertEqual(html_lines(""), "")
        self.assertIsNone(html_lines(None))

    def test_the_read_me_explains_the_tags(self):
        _row, wb = self.first_title_row(fixtures.case(1))
        notes = {row[0]: row[1] for row in wb["Read Me"].iter_rows(values_only=True)}
        self.assertIn("<br/>", notes["Line breaks"])

    def test_the_old_layout_writes_its_description_as_html_too(self):
        self.addCleanup(setattr, settings, "PRECONDITIONS_IN_FIELD", settings.PRECONDITIONS_IN_FIELD)
        settings.PRECONDITIONS_IN_FIELD = False
        row, _wb = self.first_title_row(fixtures.case(1))
        self.assertIn("<br/>\n", row[COL_DESCRIPTION])


class ExpectedResultsPerStep(ConvertCase):
    """A numbered expected result as long as the numbered steps is spread across them (settings.PAIR_EXPECTED_RESULTS)."""
    TWO_STEPS = "1. Validate Application Status 2. Validate the Dashboard"

    def expected_column(self, **changes):
        info, wb = self.build(fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1, **changes)))
        return [r[5] for r in self.step_rows(wb["Import"])], info

    def test_each_result_goes_on_its_own_step(self):
        expected, info = self.expected_column(exe=self.TWO_STEPS, exp="1. Resulting Application Status= Pending\n"
                                                                      "2. On Dashboard, shown under My Pending Tasks")
        self.assertEqual(expected, ["Resulting Application Status= Pending", "On Dashboard, shown under My Pending Tasks"])
        self.assertTrue(any("item 1 is on step 1" in n and "'001'" in n for n in info.notes), info.notes)

    def test_more_results_than_steps_stay_whole_on_the_last_step(self):
        exp = "1. Status = Invalid 2. Not on the dashboard 3. Search shows it"
        expected, info = self.expected_column(exe=self.TWO_STEPS, exp=exp)
        self.assertEqual(expected, [None, exp])
        self.assertTrue(any("different number of items than the steps" in n for n in info.notes), info.notes)

    def test_fewer_results_than_steps_stay_whole_on_the_last_step(self):
        expected, _info = self.expected_column(exp="1. Signed in 2. Home page shown")      # three steps
        self.assertEqual(expected, [None, None, "1. Signed in 2. Home page shown"])

    def test_steps_split_by_sentence_are_never_paired(self):
        expected, info = self.expected_column(exe="Validate the status. Validate the dashboard.", exp="1. Pending 2. Shown")
        self.assertEqual(expected, [None, "1. Pending 2. Shown"])
        self.assertFalse(any("different number of items" in n for n in info.notes), info.notes)

    def test_a_result_with_an_intro_line_is_not_split(self):
        exp = "Verify that:\n1. Pending\n2. Shown"
        expected, _info = self.expected_column(exe=self.TWO_STEPS, exp=exp)
        self.assertEqual(expected, [None, exp])

    def test_an_unnumbered_result_stays_on_the_last_step(self):
        expected, info = self.expected_column(exe=self.TWO_STEPS, exp="Status is Pending and it is on the dashboard")
        self.assertEqual(expected, [None, "Status is Pending and it is on the dashboard"])
        self.assertFalse(any("item 1 is on step 1" in n for n in info.notes))

    def test_the_switch_turns_it_off(self):
        self.addCleanup(setattr, settings, "PAIR_EXPECTED_RESULTS", settings.PAIR_EXPECTED_RESULTS)
        settings.PAIR_EXPECTED_RESULTS = False
        expected, _info = self.expected_column(exe=self.TWO_STEPS, exp="1. Pending 2. Shown")
        self.assertEqual(expected, [None, "1. Pending 2. Shown"])

    def test_the_command_line_can_keep_results_on_the_last_step(self):
        import contextlib, io
        from converter import cli
        self.addCleanup(setattr, settings, "PAIR_EXPECTED_RESULTS", settings.PAIR_EXPECTED_RESULTS)
        source = fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1, exe=self.TWO_STEPS, exp="1. Pending 2. Shown"))
        with contextlib.redirect_stdout(io.StringIO()):
            cli.main([source, self.path("cli.xlsx"), "Demo feature", "--area", AREA, "--results-on-last-step"])
        rows = self.step_rows(openpyxl.load_workbook(self.path("cli.xlsx"))["Import"])
        self.assertEqual([r[5] for r in rows], [None, "1. Pending 2. Shown"])

    def test_the_review_note_says_how_to_undo_a_wrong_pairing(self):
        _expected, info = self.expected_column(exe=self.TWO_STEPS, exp="1. Pending 2. Shown")
        self.assertTrue(any("--results-on-last-step" in n for n in info.notes), info.notes)

    def test_the_old_layout_never_pairs(self):
        self.addCleanup(setattr, settings, "PRECONDITIONS_IN_FIELD", settings.PRECONDITIONS_IN_FIELD)
        settings.PRECONDITIONS_IN_FIELD = False         # its steps start with the pre-condition items, so numbers would not line up
        expected, _info = self.expected_column(exe=self.TWO_STEPS, exp="1. Pending 2. Shown")
        self.assertEqual(expected[-1], "1. Pending 2. Shown")
        self.assertEqual(expected.count(None), len(expected) - 1)


class TheOldLayoutStillWorks(ConvertCase):
    """settings.PRECONDITIONS_IN_FIELD = False brings back the layout used before the Pre Condition field existed."""

    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, settings, "PRECONDITIONS_IN_FIELD", settings.PRECONDITIONS_IN_FIELD)
        settings.PRECONDITIONS_IN_FIELD = False

    def test_pre_conditions_are_the_first_steps_and_there_are_no_new_columns(self):
        _info, wb = self.build(fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1)))
        ws = wb["Import"]
        self.assertEqual([c.value for c in ws[1]][-1], "Description")
        self.assertEqual([r[4] for r in self.step_rows(ws)],
                         ["Open the sign-in page", "Have an active account", "Enter the user name", "Enter the password",
                          "Click Sign in"])
        self.assertIn("Automated: No", self.title_rows(ws)[0][COL_DESCRIPTION])

    def test_an_unnumbered_precondition_is_flagged_again(self):
        info, _wb = self.build(fixtures.simple_document(self.path("src.xlsx"),
                                                        fixtures.case(1, pre="Have an account\nBe signed out")))
        self.assertTrue(any("not a clean 1..n numbered list" in n for n in info.notes), info.notes)


class IterationPathColumn(ConvertCase):
    ITERATION = "Demo Project\\Team\\Academic Year 2026 -2027"

    def test_without_an_iteration_there_is_no_column(self):
        _info, wb = self.build(fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1)))
        self.assertNotIn("Iteration Path", [c.value for c in wb["Import"][1]])

    def test_with_one_every_title_row_carries_it_and_step_rows_do_not(self):
        _info, wb = self.build(fixtures.simple_document(self.path("src.xlsx"), fixtures.case(1), fixtures.case(2)),
                               iteration=self.ITERATION)
        ws = wb["Import"]
        headers = [c.value for c in ws[1]]
        self.assertEqual(headers[-1], "Iteration Path")
        column = len(headers) - 1
        self.assertEqual([row[column] for row in self.title_rows(ws)], [self.ITERATION, self.ITERATION])
        self.assertEqual({row[column] for row in self.step_rows(ws)}, {None})
        read_me = "\n".join(str(c) for row in wb["Read Me"].iter_rows(values_only=True) for c in row if c)
        self.assertIn(self.ITERATION, read_me)

    def test_the_other_columns_do_not_move(self):
        _info, plain = self.build(fixtures.simple_document(self.path("a.xlsx"), fixtures.case(1)), name="a_out.xlsx")
        _info, with_it = self.build(fixtures.simple_document(self.path("b.xlsx"), fixtures.case(1)), name="b_out.xlsx",
                                    iteration=self.ITERATION)
        self.assertEqual([c.value for c in with_it["Import"][1]][:-1], [c.value for c in plain["Import"][1]])
