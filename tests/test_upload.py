"""The test case upload, against a fake Azure DevOps that keeps what it is sent and hands it back.

The real thing was proved by hand first (Dec 3, test cases 191979-191980): the Steps XML, step pictures, the custom
fields, the suite. These tests pin that shape down and prove the parts that matter at scale: nothing is created on a
dry run, a column with no field stops the run before anything is made, a second upload creates no duplicates, and
every case is read back and compared.
"""
import json
import os
import re
import tempfile
import unittest
import urllib.parse

import _paths  # noqa: F401
import fixtures
from converter.convert import convert
from defects import ado
from test_alm import FakeResponse
from uploader import steps_xml, workbook
from uploader.upload import Uploader

CONFIG = ado.AdoConfig(base_url="https://dev.azure.com/demo", project="Demo")
AREA = "Demo\\Area"
FIELDS = {"Title": "System.Title", "Area Path": "System.AreaPath", "Iteration Path": "System.IterationPath",
          "Description": "System.Description", "Assigned To": "System.AssignedTo", "Pre Condition": "Custom.PreCondition",
          "Automated": "Custom.Automated", "Automation Comment": "Custom.AutomationComment",
          "Steps": "Microsoft.VSTS.TCM.Steps"}
TYPES = {"Custom.PreCondition": "html", "Custom.Automated": "string", "Custom.AutomationComment": "html"}


class FakeAdo:
    """Enough of Azure DevOps for an upload: fields, paths, plans and suites, WIQL on tags, work items, attachments."""

    def __init__(self, missing_paths=(), assigns_creator=True, key_field=False):
        self.fields = dict(FIELDS, **({"Upload Key": "Custom.UploadKey"} if key_field else {}))
        self.items, self.suites, self.calls = {}, {10: {"name": "Root", "parent": None, "cases": []}}, []
        self.missing_paths, self.assigns_creator, self.next_id = set(missing_paths), assigns_creator, 1000

    def open(self, request):
        url = urllib.parse.urlparse(request.full_url)
        path, query = urllib.parse.unquote(url.path), urllib.parse.parse_qs(url.query)
        method = request.get_method()
        body = json.loads(request.data) if request.data and not path.endswith("/attachments") else None
        self.calls.append((method, path))
        return FakeResponse(json.dumps(self.answer(method, path, query, body)).encode("utf-8"))

    refuse_test_plans = False

    def answer(self, method, path, query, body):
        if path.endswith("/_apis/connectionData"):
            return {"authenticatedUser": {"providerDisplayName": "A Tester"}}
        if "/_apis/projects/" in path:
            return {"name": path.rsplit("/", 1)[-1]}
        if "/_apis/testplan/" in path and self.refuse_test_plans:
            import urllib.error, io
            raise urllib.error.HTTPError(path, 401, "no", {}, io.BytesIO(b"no Test Management scope"))
        if path.endswith("/_apis/testplan/plans"):
            return {"value": [{"id": 2, "name": "Zeta plan"}, {"id": 1, "name": "Alpha plan"}]}
        if path.endswith("/workitemtypes/Test Case/fields"):
            return {"value": [{"name": n, "referenceName": r} for n, r in self.fields.items()]}
        if "/_apis/wit/fields/" in path:
            return {"type": TYPES.get(path.rsplit("/", 1)[-1], "string")}
        if "/classificationnodes/" in path:
            if any(p in path for p in self.missing_paths):
                import urllib.error, io
                raise urllib.error.HTTPError(path, 404, "no", {}, io.BytesIO(b"missing"))
            return {}
        if path.endswith("/_apis/testplan/Plans/1/suites"):
            if method == "POST":
                self.next_id += 1
                self.suites[self.next_id] = {"name": body["name"], "parent": body["parentSuite"]["id"], "cases": []}
                return {"id": self.next_id}
            return {"value": [{"id": i, "name": s["name"], "parentSuite": {"id": s["parent"]} if s["parent"] else None}
                              for i, s in self.suites.items()]}
        match = re.search(r"/Suites/(\d+)/TestCase$", path)
        if match:
            suite = self.suites[int(match.group(1))]
            if method == "POST":
                suite["cases"] += [item["workItem"]["id"] for item in body]
            return {"value": [{"workItem": {"id": i}} for i in suite["cases"]]}
        if path.endswith("/_apis/wit/wiql") and "[Custom.UploadKey] IN" in body["query"]:
            keys = set(re.findall(r"'([0-9a-f]{16})'", body["query"]))
            return {"workItems": [{"id": i} for i, item in self.items.items()
                                  if item["fields"].get("Custom.UploadKey") in keys]}
        if path.endswith("/_apis/wit/wiql"):
            tags = re.findall(r"CONTAINS '([^']+)'", body["query"])
            return {"workItems": [{"id": i} for i, item in self.items.items()
                                  if set(tags) & set(t.strip() for t in item["fields"].get("System.Tags", "").split(";"))]}
        if path.endswith("/_apis/wit/attachments"):
            return {"url": f"https://dev.azure.com/demo/_apis/wit/attachments/{query['fileName'][0]}"}
        if path.endswith("/_apis/wit/workitems/$Test Case"):
            self.next_id += 1
            fields, relations = {}, []
            for op in body:
                if op["path"] == "/relations/-":
                    relations.append(op["value"])
                else:
                    fields[op["path"].split("/")[-1]] = op["value"]
            if self.assigns_creator and not fields.get("System.AssignedTo"):
                fields["System.AssignedTo"] = {"displayName": "The Uploader"} if "System.AssignedTo" not in fields else None
            fields["System.Steps"] = None
            fields = {k: v for k, v in fields.items() if v not in (None, "")}
            self.items[self.next_id] = {"id": self.next_id, "fields": fields, "relations": relations}
            return self.items[self.next_id]
        match = re.search(r"/_apis/wit/workitems/(\d+)$", path)
        if match:
            item = self.items[int(match.group(1))]
            if method == "PATCH":
                for op in body:
                    name = op["path"].split("/")[-1]
                    if op["value"] in (None, ""):
                        item["fields"].pop(name, None)
                    else:
                        item["fields"][name] = op["value"]
            return item
        if path.endswith("/_apis/wit/workitems"):
            ids = [int(i) for i in query["ids"][0].split(",")]
            return {"value": [self.items[i] for i in ids if i in self.items]}
        raise AssertionError(f"the fake was not expecting {method} {path}")


class UploadCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger = os.path.join(self.tmp.name, "reports", "uploaded.jsonl")

    def path(self, name):
        return os.path.join(self.tmp.name, name)

    def converted(self, *cases, picture_row=None, name="Doc_AzureDevOps_Import_V1.xlsx"):
        source = fixtures.simple_document(self.path("src.xlsx"), *cases)
        if picture_row is not None:
            fixtures.add_picture(source, row0=picture_row, col0=5)          # an Expected Result picture
        out = self.path(name)
        convert(source, out, "Demo feature", area=AREA)
        return out

    def uploader(self, fake=None, token="pat"):
        self.fake = fake or FakeAdo()
        session = ado.AdoSession(CONFIG, token=token, opener=self.fake, dry_run=token is None)
        return Uploader(session, ledger_path=self.ledger)


class ReadingTheWorkbook(UploadCase):
    def test_the_cases_steps_and_fields_come_back_as_written(self):
        out = self.converted(fixtures.case(1), fixtures.case(2, exp="Second result"))
        self.assertEqual(workbook.import_sheets(out), [("Import", 2)])
        cases = workbook.read_sheet(out, "Import")
        self.assertEqual([c.title for c in cases], ["Sign in, variant 1", "Sign in, variant 2"])
        self.assertEqual(cases[0].steps, [("Enter the user name", None), ("Enter the password", None),
                                          ("Click Sign in", "The home page is shown")])
        self.assertEqual(cases[0].values["Automated"], "No")
        self.assertIn("<br/>", cases[0].values["Pre Condition"])

    def test_an_expected_result_picture_belongs_to_the_last_step(self):
        out = self.converted(fixtures.case(1, exp=None), picture_row=1)
        case = workbook.read_sheet(out, "Import")[0]
        self.assertEqual(len(case.pictures), 1)
        self.assertEqual(case.pictures[0].step, 3)
        self.assertTrue(os.path.isfile(case.pictures[0].path))

    def test_keys_survive_a_new_version_but_not_a_different_document(self):
        one = workbook.read_sheet(self.converted(fixtures.case(1)), "Import")[0].key
        again = workbook.read_sheet(self.converted(fixtures.case(1), name="Doc_AzureDevOps_Import_V2.xlsx"), "Import")[0].key
        other = workbook.read_sheet(self.converted(fixtures.case(1), name="Other_AzureDevOps_Import_V1.xlsx"), "Import")[0].key
        self.assertEqual(one, again)
        self.assertNotEqual(one, other)

    def test_an_exact_repeat_gets_its_own_key(self):
        cases = workbook.read_sheet(self.converted(fixtures.case(1), fixtures.case(1)), "Import")
        self.assertNotEqual(cases[0].key, cases[1].key)

    def test_a_sheet_that_is_not_an_import_sheet_is_refused(self):
        with self.assertRaises(workbook.WorkbookError):
            workbook.read_sheet(self.converted(fixtures.case(1)), "Read Me")


class TheStepsField(unittest.TestCase):
    def test_round_trip_with_line_breaks_and_html_characters(self):
        steps = [("Open the page", None), ("Click <OK> & wait", "1. A\n2. B & <C>")]
        xml = steps_xml.build(steps)
        self.assertIn('<steps id="0" last="3">', xml)
        self.assertIn('type="ActionStep"', xml)
        self.assertIn('type="ValidateStep"', xml)
        self.assertEqual(steps_xml.parse(xml), [("Open the page", ""), ("Click <OK> & wait", "1. A\n2. B & <C>")])

    def test_what_azure_devops_actually_stored_on_dec_3(self):
        stored = ('<steps id="0" last="3"><step id="2" type="ActionStep"><parameterizedString isformatted="true">Open'
                  '</parameterizedString><parameterizedString isformatted="true"></parameterizedString><description />'
                  '</step><step id="3" type="ValidateStep"><parameterizedString isformatted="true">Close</parameterizedString>'
                  '<parameterizedString isformatted="true">1. A&lt;br&gt;2. B &amp;amp; &amp;lt; x &amp;gt;'
                  '</parameterizedString><description /></step></steps>')
        self.assertEqual(steps_xml.parse(stored), [("Open", ""), ("Close", "1. A\n2. B & < x >")])

    def test_step_ids_start_at_two(self):
        self.assertEqual(steps_xml.step_id(1), 2)


class DryRun(UploadCase):
    def test_nothing_is_created(self):
        out = self.converted(fixtures.case(1), fixtures.case(2))
        run = self.uploader().run(out, "Import", 1, 10, create=False)
        self.assertEqual([r.status for r in run.results], ["would create", "would create"])
        self.assertFalse(any(m == "POST" and "workitems/$" in p for m, p in self.fake.calls))
        self.assertTrue(run.summary().startswith("Dry run: 2 test case(s) on Import, 2 would be created"))

    def test_a_column_with_no_field_stops_the_run_before_anything_is_made(self):
        out = self.converted(fixtures.case(1))
        import openpyxl
        wb = openpyxl.load_workbook(out)
        ws = wb["Import"]
        for cell in ws[1]:
            if cell.value == "Pre Condition":
                cell.value = "Pre Requisite"           # the form label, as happened on Dec 2
        wb.save(out)
        run = self.uploader().run(out, "Import", 1, 10, create=True)
        self.assertEqual(run.results, [])
        self.assertIn("'Pre Requisite' column", run.summary())
        self.assertFalse(any(m == "POST" and "workitems/$" in p for m, p in self.fake.calls))

    def test_a_missing_area_path_stops_the_run(self):
        out = self.converted(fixtures.case(1))
        run = self.uploader(FakeAdo(missing_paths=("Area",))).run(out, "Import", 1, 10, create=True)
        self.assertIn("does not exist", run.summary())
        self.assertEqual(run.results, [])

    def test_a_suite_from_another_plan_is_refused(self):
        run = self.uploader().run(self.converted(fixtures.case(1)), "Import", 1, 999, create=True)
        self.assertIn("Suite 999 is not in test plan 1", run.summary())

    def test_without_a_token_a_create_is_refused(self):
        run = self.uploader(token=None).run(self.converted(fixtures.case(1)), "Import", 1, 10, create=True)
        self.assertIn("No token", run.summary())


class Creating(UploadCase):
    def setUp(self):
        super().setUp()
        self.out = self.converted(fixtures.case(1, exp=None), fixtures.case(2, pre="Have <an> account & more"),
                                  picture_row=1)
        self.up = self.uploader()
        self.run_ = self.up.run(self.out, "Import", 1, 10, create=True)

    def test_each_case_is_created_added_to_the_suite_and_reads_back_the_same(self):
        self.assertEqual([r.status for r in self.run_.results], ["created", "created"])
        self.assertEqual([r.mismatches for r in self.run_.results], [[], []])
        ids = [r.work_item_id for r in self.run_.results]
        self.assertEqual(self.fake.suites[10]["cases"], ids)

    def test_the_fields_are_the_project_fields_and_html_ones_carry_br(self):
        fields = self.fake.items[self.run_.results[1].work_item_id]["fields"]
        self.assertEqual(fields["Custom.PreCondition"], "Have &lt;an&gt; account &amp; more")
        self.assertEqual(fields["Custom.Automated"], "No")
        self.assertIn("<br/>", fields["System.Description"])
        self.assertNotIn("\n", fields["System.Description"])
        self.assertEqual(fields["System.AreaPath"], AREA)
        self.assertNotIn("System.State", fields)                  # a new test case starts in Design whatever the sheet says

    def test_assigned_to_is_left_blank_like_the_excel_import(self):
        for r in self.run_.results:
            self.assertNotIn("System.AssignedTo", self.fake.items[r.work_item_id]["fields"])

    def test_the_picture_is_on_the_last_step(self):
        relations = self.fake.items[self.run_.results[0].work_item_id]["relations"]
        self.assertEqual(len(relations), 1)
        self.assertEqual(relations[0]["attributes"]["comment"], "[TestStep=4]:")      # step 3 has id 4

    def test_each_case_is_tagged_and_written_to_the_ledger(self):
        tags = self.fake.items[self.run_.results[0].work_item_id]["fields"]["System.Tags"]
        self.assertTrue(tags.startswith("tc-upload; tc-upload:"))
        with open(self.ledger, encoding="utf-8") as fh:
            lines = [json.loads(line) for line in fh]
        self.assertEqual([line["work_item_id"] for line in lines], [r.work_item_id for r in self.run_.results])

    def test_a_second_upload_creates_nothing(self):
        again = self.up.run(self.out, "Import", 1, 10, create=True)
        self.assertEqual([r.status for r in again.results], ["already in Azure DevOps"] * 2)
        self.assertEqual([r.work_item_id for r in again.results], [r.work_item_id for r in self.run_.results])
        self.assertEqual(len(self.fake.items), 2)

    def test_a_case_that_reads_back_differently_is_reported(self):
        case = workbook.read_sheet(self.out, "Import")[0]
        item = self.fake.items[self.run_.results[0].work_item_id]
        item["fields"]["System.Title"] = "Something else"
        mapping, _ = self.up.field_map([case])
        self.assertTrue(any(m.startswith("Title:") for m in self.up.compare(case, mapping, item)))


class TheUploadKeyField(UploadCase):
    """Dec 3: one tag per test case would flood the project's shared tag list, so the key goes in an "Upload Key" field
    when the project has one. Test cases tagged the old way must still be recognised."""

    def test_with_the_field_the_key_goes_there_and_only_the_shared_tag_is_added(self):
        out = self.converted(fixtures.case(1))
        run = self.uploader(FakeAdo(key_field=True)).run(out, "Import", 1, 10, create=True)
        fields = self.fake.items[run.results[0].work_item_id]["fields"]
        self.assertEqual(fields["System.Tags"], "tc-upload")
        self.assertEqual(fields["Custom.UploadKey"], workbook.read_sheet(out, "Import")[0].key)
        self.assertEqual(run.results[0].mismatches, [])
        self.assertEqual(run.notes, [])

    def test_with_the_field_a_second_upload_creates_nothing(self):
        out = self.converted(fixtures.case(1), fixtures.case(2))
        up = self.uploader(FakeAdo(key_field=True))
        up.run(out, "Import", 1, 10, create=True)
        again = up.run(out, "Import", 1, 10, create=True)
        self.assertEqual([r.status for r in again.results], ["already in Azure DevOps"] * 2)
        self.assertEqual(len(self.fake.items), 2)

    def test_cases_tagged_before_the_field_existed_are_still_recognised(self):
        out = self.converted(fixtures.case(1))
        fake = FakeAdo()
        self.uploader(fake).run(out, "Import", 1, 10, create=True)            # tagged the old way
        fake.fields["Upload Key"] = "Custom.UploadKey"                         # then the field is added
        again = self.uploader(fake).run(out, "Import", 1, 10, create=True)
        self.assertEqual([r.status for r in again.results], ["already in Azure DevOps"])
        self.assertEqual(len(fake.items), 1)

    def test_without_the_field_the_run_says_so(self):
        run = self.uploader().run(self.converted(fixtures.case(1)), "Import", 1, 10, create=False)
        self.assertIn("no 'Upload Key' field", " ".join(run.notes))


class LanguageTagsOnUpload(UploadCase):
    def test_the_language_tag_goes_with_the_upload_tag_and_reads_back(self):
        headers = list(fixtures.HEADERS)
        headers[5] = "Expected Result (EN)"
        headers.append("Expected Result (FR)")
        source = fixtures.write_workbook(self.path("src.xlsx"), {"Cases": [headers, fixtures.case(1) + ["La page"]]})
        out = self.path("Doc_AzureDevOps_Import_V1.xlsx")
        convert(source, out, "Demo feature", area=AREA)
        up = self.uploader(FakeAdo(key_field=True))
        run = up.run(out, "FR Import", 1, 10, create=True)
        item = self.fake.items[run.results[0].work_item_id]
        self.assertEqual(item["fields"]["System.Tags"], "tc-upload; French")
        self.assertEqual(run.results[0].mismatches, [])
        item["fields"]["System.Tags"] = "tc-upload"                      # as if the tag had been lost
        case = workbook.read_sheet(out, "FR Import")[0]
        mapping, _ = up.field_map([case])
        self.assertIn("Tags: French did not read back", up.compare(case, mapping, item))


class EverySheet(UploadCase):
    def test_a_suite_per_sheet_is_found_or_made(self):
        up = self.uploader()
        self.assertIsNone(up.suite_for_sheet(1, 10, "EN Import", create=False))
        made = up.suite_for_sheet(1, 10, "EN Import", create=True)
        self.assertEqual(self.fake.suites[made]["name"], "EN Import")
        self.assertEqual(up.suite_for_sheet(1, 10, "EN Import", create=True), made)       # found, not made twice


if __name__ == "__main__":
    unittest.main()
