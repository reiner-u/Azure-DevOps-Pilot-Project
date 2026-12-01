"""Tests for the Azure DevOps client, the ledger and the ALM-to-ADO migration, all against fakes.

Nothing here touches a real server, and nothing creates a work item. The point is that the parts that would be
expensive to get wrong in production -- the dry run writing nothing, the resume skipping what is done, one bad defect
not stopping a run -- are proved here instead of discovered at 3am during a migration.
"""
import io
import json
import os
import tempfile
import unittest
import urllib.error

import _paths  # noqa: F401
from defects import ado, mapping, migrate as migration
from defects.ledger import Ledger
from test_alm import FakeOpener, FakeResponse, entity, session_with      # the ALM fakes, reused

CONFIG = ado.AdoConfig(base_url="https://dev.azure.com/demo", project="Demo", alm_id_field="Custom.ALMID")

DEFECT = {"id": "19548", "name": "Sign-in page shows the wrong message", "description": "<html>steps</html>",
          "status": "Ready For Retest", "severity": "2-High", "priority": "1-Must Have", "attachment": "Y",
          "user-03": "Fixed", "user-04": "Data issue", "detected-by": "someone", "creation-time": "2015-04-23"}


class AdoFakeOpener(FakeOpener):
    """The ALM fake, matching on the end of the path: an Azure DevOps base_url carries the organisation in the path
    (https://dev.azure.com/demo), so the keys in a test read as "/_apis/..." rather than "/demo/Demo/_apis/...".""" 

    def _match(self, table, method, path):
        for key in table:
            wanted = key if isinstance(key, str) else key[1]
            if (isinstance(key, str) or key[0] == method) and path.endswith(wanted):
                return table[key]
        return None

    def open(self, request):
        path = "/" + request.full_url.split("://", 1)[-1].split("/", 1)[-1].split("?")[0]
        method = request.get_method()
        self.calls.append({"method": method, "path": path, "url": request.full_url,
                           "headers": dict(request.header_items()), "body": request.data})
        code = self._match(self.errors, method, path)
        if code:
            raise urllib.error.HTTPError(request.full_url, code, "no", {}, io.BytesIO(b"ADO says no"))
        answer = self._match(self.answers, method, path)
        if isinstance(answer, bytes):
            return FakeResponse(answer)
        return FakeResponse(json.dumps(answer if answer is not None else {}).encode("utf-8"))


def ado_session(answers=None, errors=None, dry_run=False, token="pat"):
    opener = AdoFakeOpener(answers, errors)
    return ado.AdoSession(CONFIG, token=token, opener=opener, dry_run=dry_run), opener


class CreatingABug(unittest.TestCase):
    def test_the_fields_become_a_json_patch(self):
        session, opener = ado_session({"/Demo/_apis/wit/workitems/$Bug": {"id": 190313}})
        new_id = session.create_bug({"System.Title": "A bug", "Microsoft.VSTS.Common.Priority": "1"})
        self.assertEqual(new_id, 190313)
        body = json.loads(opener.calls[0]["body"])
        self.assertEqual(body, [{"op": "add", "path": "/fields/System.Title", "value": "A bug"},
                                {"op": "add", "path": "/fields/Microsoft.VSTS.Common.Priority", "value": "1"}])
        self.assertEqual(opener.calls[0]["headers"].get("Content-type"), "application/json-patch+json")

    def test_blank_fields_are_left_out_rather_than_sent_empty(self):
        session, opener = ado_session({"/Demo/_apis/wit/workitems/$Bug": {"id": 1}})
        session.create_bug({"System.Title": "A bug", "Microsoft.VSTS.Common.Severity": ""})
        self.assertEqual(len(json.loads(opener.calls[0]["body"])), 1)

    def test_attachments_are_linked_in_the_create_call(self):
        session, opener = ado_session({"/Demo/_apis/wit/workitems/$Bug": {"id": 7}})
        session.create_bug({"System.Title": "A bug"}, ["https://dev.azure.com/demo/_apis/wit/attachments/abc"])
        relation = json.loads(opener.calls[0]["body"])[-1]
        self.assertEqual(relation["path"], "/relations/-")
        self.assertEqual(relation["value"]["rel"], "AttachedFile")

    def test_a_server_that_refuses_relations_on_create_gets_them_patched_on_after(self):
        """Relations on create are not documented, so the client has to cope with a server that rejects them."""
        attempts = {"n": 0}
        original = AdoFakeOpener.open

        def sometimes_refuse(self, request):
            if request.get_method() == "POST" and "workitems/$Bug" in request.full_url:
                attempts["n"] += 1
                if attempts["n"] == 1:
                    raise urllib.error.HTTPError(request.full_url, 400, "no", {}, io.BytesIO(b"bad relation"))
            return original(self, request)

        AdoFakeOpener.open = sometimes_refuse
        self.addCleanup(setattr, AdoFakeOpener, "open", original)
        session, opener = ado_session({"/Demo/_apis/wit/workitems/$Bug": {"id": 7},
                                       "/_apis/wit/workitems/7": {"id": 7}})
        self.assertEqual(session.create_bug({"System.Title": "A bug"}, ["https://x/attachments/abc"]), 7)
        self.assertTrue(opener.paths()[-1].endswith("/_apis/wit/workitems/7"))

    def test_the_token_goes_in_as_basic_auth_with_no_user_name(self):
        session, opener = ado_session({"/Demo/_apis/wit/workitems/$Bug": {"id": 1}})
        session.create_bug({"System.Title": "A bug"})
        import base64
        self.assertEqual(opener.calls[0]["headers"].get("Authorization"),
                         "Basic " + base64.b64encode(b":pat").decode())

    def test_an_error_says_what_and_why(self):
        session, _ = ado_session(errors={"/Demo/_apis/wit/workitems/$Bug": 403})
        with self.assertRaises(ado.AdoError) as caught:
            session.create_bug({"System.Title": "A bug"})
        self.assertIn("403", str(caught.exception))


class AttachmentNames(unittest.TestCase):
    """ALM defect 18623's "RE OSAP# 18623.msg" arrived in ADO as "RE OSAP": the hash cut the name, and with it the
    extension, so Windows could not open an otherwise perfectly good Outlook message."""

    def test_a_hash_no_longer_eats_the_extension(self):
        self.assertEqual(ado.safe_attachment_name("RE OSAP# 18623.msg"), "RE OSAP- 18623.msg")

    def test_ordinary_names_including_spaces_are_left_alone(self):
        for name in ("20382.docx", "Leaving ADD Bursary screen message for BSWD.msg", "RichContentImage_1_1.PNG"):
            self.assertEqual(ado.safe_attachment_name(name), name)

    def test_an_empty_name_still_gets_one(self):
        self.assertEqual(ado.safe_attachment_name(""), "attachment")
        self.assertEqual(ado.safe_attachment_name(None), "attachment")

    def test_the_cleaned_name_is_what_is_uploaded(self):
        session, opener = ado_session({"/_apis/wit/attachments": {"url": "https://x/1"}})
        session.upload_attachment("RE OSAP# 18623.msg", b"data")
        self.assertIn("RE+OSAP-+18623.msg", opener.calls[0]["url"])


class ADryRun(unittest.TestCase):
    """The whole point of the default mode: it must not send anything."""

    def test_nothing_is_sent_and_no_token_is_needed(self):
        opener = AdoFakeOpener()
        session = ado.AdoSession(CONFIG, token=None, opener=opener, dry_run=True)
        self.assertIsNone(session.upload_attachment("x.png", b"12345"))
        self.assertIsNone(session.create_bug({"System.Title": "A bug"}))
        self.assertEqual(opener.calls, [])
        self.assertEqual(session.created, 1)
        self.assertEqual(session.uploaded_bytes, 5)

    def test_a_real_run_without_a_token_is_refused_before_anything_happens(self):
        with self.assertRaises(ado.AdoError):
            ado.AdoSession(CONFIG, token=None, opener=AdoFakeOpener(), dry_run=False)


class TheLedger(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "sub", "ledger.jsonl")

    def test_what_is_written_is_still_there_after_reopening(self):
        ledger = Ledger(self.path)
        ledger.record(5, 190313, files=2, byte_count=1000)
        again = Ledger(self.path)
        self.assertIn("5", again)
        self.assertEqual(again.entries["5"]["work_item_id"], 190313)
        self.assertEqual(again.totals(), {"defects": 1, "files": 2, "bytes": 1000})

    def test_todo_leaves_out_what_is_done(self):
        ledger = Ledger(self.path)
        ledger.record(5, 1)
        ledger.record(19548, 2)
        self.assertEqual(ledger.todo(["5", "19548", "44133"]), ["44133"])

    def test_a_half_written_last_line_does_not_break_it(self):
        """A crash mid-write leaves a broken line; the ledger has to survive its own worst day."""
        ledger = Ledger(self.path)
        ledger.record(5, 1)
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write('{"alm_id": "999", "work_ite')
        self.assertEqual(len(Ledger(self.path)), 1)

    def test_it_can_be_checked_against_what_ado_really_has(self):
        ledger = Ledger(self.path)
        ledger.record(5, 1)
        ledger.record(19548, 2)
        missing_in_ado, missing_in_ledger = ledger.check_against({"5": 1, "44133": 3})
        self.assertEqual(missing_in_ado, ["19548"])
        self.assertEqual(missing_in_ledger, ["44133"])


class MigratingOneDefect(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.ledger = Ledger(os.path.join(self.dir.name, "ledger.jsonl"))
        attachments = {"entities": [entity(name="shot.png", **{"file-size": "9"})]}
        self.source, self.source_opener = session_with({
            "/qcbin/rest/domains/D/projects/P/defects/19548/attachments": attachments,
            "/qcbin/rest/domains/D/projects/P/defects/19548/attachments/shot.png": b"123456789"})
        self.target, self.target_opener = ado_session({
            "/Demo/_apis/wit/attachments": {"id": "abc", "url": "https://dev.azure.com/demo/_apis/wit/attachments/abc"},
            "/Demo/_apis/wit/workitems/$Bug": {"id": 190313}})

    def test_the_attachment_goes_from_alm_straight_into_ado(self):
        result = migration.migrate_defect(DEFECT, self.source, self.target, "Area\\Path", self.ledger)
        self.assertEqual(result.work_item_id, 190313)
        self.assertEqual((result.files, result.bytes), (1, 9))
        self.assertTrue(any(p.endswith("/_apis/wit/attachments") for p in self.target_opener.paths()))
        self.assertIn("19548", self.ledger)

    def test_nothing_is_written_to_disk(self):
        migration.migrate_defect(DEFECT, self.source, self.target, "Area\\Path", self.ledger)
        self.assertEqual(sorted(os.listdir(self.dir.name)), ["ledger.jsonl"])

    def test_a_defect_already_in_the_ledger_is_skipped_without_any_calls(self):
        self.ledger.record("19548", 111)
        before = len(self.target_opener.calls)
        result = migration.migrate_defect(DEFECT, self.source, self.target, "Area\\Path", self.ledger)
        self.assertIn("already migrated", result.skipped)
        self.assertEqual(len(self.target_opener.calls), before)

    def test_the_whole_way_through_a_migration_the_picture_points_at_ado(self):
        html = '<html><img src="file://[IMAGE_BASE_PATH_PLACEHOLDER]shot.png" /></html>'
        source, _ = session_with({
            "/qcbin/rest/domains/D/projects/P/defects/19548/attachments":
                {"entities": [entity(name="shot.png", **{"file-size": "9"})]},
            "/qcbin/rest/domains/D/projects/P/defects/19548/attachments/shot.png": b"123456789"})
        created = {}
        target, _ = ado_session({"/_apis/wit/attachments": {"url": "https://dev.azure.com/demo/_apis/wit/att/abc"},
                                 "/_apis/wit/workitems/$Bug": {"id": 5}})
        original_create = target.create_bug
        target.create_bug = lambda fields, urls=(), comment="": created.update(fields) or original_create(
            fields, urls, comment)
        migration.migrate_defect(dict(DEFECT, description=html), source, target, "A", self.ledger)
        self.assertIn('src="https://dev.azure.com/demo/_apis/wit/att/abc"',
                      created["Microsoft.VSTS.TCM.ReproSteps"])

    def test_a_defect_with_no_attachment_flag_is_not_asked_for_files(self):
        quiet = dict(DEFECT, attachment="N")
        migration.migrate_defect(quiet, self.source, self.target, "Area\\Path", self.ledger)
        self.assertNotIn("GET /qcbin/rest/domains/D/projects/P/defects/19548/attachments",
                         self.source_opener.paths())

    def test_one_bad_defect_does_not_stop_the_run(self):
        target, _ = ado_session(errors={"/Demo/_apis/wit/workitems/$Bug": 500})
        results = migration.migrate([DEFECT, dict(DEFECT, id="19549")], self.source, target, "A", self.ledger)
        self.assertEqual(len(results), 2)
        self.assertTrue(all(r.failed for r in results))
        self.assertEqual(migration.summarise(results)["failed"], 2)

    def test_unmapped_values_are_reported_rather_than_guessed(self):
        odd = dict(DEFECT, severity="9-Unheard Of")
        result = migration.migrate_defect(odd, self.source, self.target, "Area\\Path", self.ledger)
        self.assertIn("severity='9-Unheard Of'", result.unmapped)

    def test_a_dry_run_creates_nothing_and_writes_no_ledger_line(self):
        target = ado.AdoSession(CONFIG, token=None, opener=AdoFakeOpener(), dry_run=True)
        result = migration.migrate_defect(DEFECT, self.source, target, "Area\\Path", self.ledger)
        self.assertIsNone(result.work_item_id)
        self.assertNotIn("19548", self.ledger)


class NotCreatingDuplicates(unittest.TestCase):
    """Azure DevOps is the authority on what has already been migrated, not the local ledger file."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.ledger = Ledger(os.path.join(self.dir.name, "ledger.jsonl"))
        self.source, _ = session_with()

    def target_that_knows(self, alm_ids):
        """An ADO fake whose WIQL answer and work item lookup report these ALM IDs as already there."""
        work_items = [{"id": 900 + n} for n, _ in enumerate(alm_ids)]
        details = {"value": [{"id": item["id"], "fields": {"Custom.ALMID": alm_id}}
                             for item, alm_id in zip(work_items, alm_ids)]}
        return ado_session({"/_apis/wit/wiql": {"workItems": work_items}, "/_apis/wit/workitems": details,
                            "/_apis/wit/workitems/$Bug": {"id": 1}})

    def test_a_defect_already_in_ado_is_not_created_again_even_with_an_empty_ledger(self):
        target, opener = self.target_that_knows(["19548"])
        results = migration.migrate([DEFECT], self.source, target, "A", self.ledger)
        self.assertIn("already in Azure DevOps", results[0].skipped)
        self.assertFalse(any(p.endswith("/_apis/wit/workitems/$Bug") for p in opener.paths()))

    def test_the_ledger_heals_itself_from_what_ado_reports(self):
        """The run that died after creating the work item but before writing the ledger line."""
        target, _ = self.target_that_knows(["19548"])
        migration.migrate([DEFECT], self.source, target, "A", self.ledger)
        self.assertIn("19548", self.ledger)
        self.assertEqual(self.ledger.entries["19548"]["work_item_id"], 900)

    def test_a_stale_ledger_does_not_stop_a_re_run_after_the_bugs_were_deleted(self):
        """Delete the work items in ADO and run again: the ledger still lists them, and ADO must win."""
        self.ledger.record("19548", 190313)
        target, opener = self.target_that_knows([])          # ADO has nothing
        results = migration.migrate([DEFECT], self.source, target, "A", self.ledger)
        self.assertEqual(results[0].work_item_id, 1)
        self.assertEqual(results[0].skipped, "")

    def test_the_ledger_is_still_obeyed_when_ado_cannot_be_asked(self):
        self.ledger.record("19548", 190313)
        session = ado.AdoSession(CONFIG, token=None, opener=AdoFakeOpener(), dry_run=True)
        results = migration.migrate([DEFECT], self.source, session, "A", self.ledger)
        self.assertIn("already migrated", results[0].skipped)

    def test_a_defect_ado_does_not_have_is_still_created(self):
        target, opener = self.target_that_knows([])
        results = migration.migrate([DEFECT], self.source, target, "A", self.ledger)
        self.assertEqual(results[0].work_item_id, 1)

    def test_without_the_alm_id_field_ado_cannot_be_asked(self):
        config = ado.AdoConfig(base_url="https://dev.azure.com/demo", project="Demo", alm_id_field="")
        session = ado.AdoSession(config, token="pat", opener=AdoFakeOpener(), dry_run=False)
        self.assertIsNone(migration.already_in_ado(session, [DEFECT]))   # None means "could not ask", not "has none"

    def test_a_dry_run_without_a_token_cannot_be_asked_either(self):
        session = ado.AdoSession(CONFIG, token=None, opener=AdoFakeOpener(), dry_run=True)
        self.assertIsNone(migration.already_in_ado(session, [DEFECT]))   # None means "could not ask", not "has none"

    def test_a_long_list_is_asked_for_in_chunks(self):
        target, opener = ado_session({"/_apis/wit/wiql": {"workItems": []}})
        target.existing_alm_ids([str(n) for n in range(450)], chunk=200)
        self.assertEqual(sum(1 for p in opener.paths() if p.endswith("/_apis/wit/wiql")), 3)


class TheFieldMapping(unittest.TestCase):
    def test_an_alm_defect_becomes_bug_fields(self):
        fields = mapping.bug_fields_from_alm(DEFECT, "Area\\Path", alm_id_field="Custom.ALMID")
        self.assertEqual(fields["System.Title"], "Sign-in page shows the wrong message")
        self.assertEqual(fields["System.AreaPath"], "Area\\Path")
        self.assertEqual(fields["Microsoft.VSTS.Common.Severity"], "2 - High")
        self.assertEqual(fields["Microsoft.VSTS.Common.Priority"], "1")
        self.assertEqual(fields["Custom.ALMID"], "19548")
        self.assertIn("ALM defect ID: 19548", fields["Microsoft.VSTS.TCM.SystemInfo"])
        self.assertIn("ALM-status-Ready For Retest", fields["System.Tags"])

    def test_state_is_never_set_because_a_new_work_item_cannot_have_one(self):
        fields = mapping.bug_fields_from_alm(DEFECT, "Area\\Path")
        self.assertNotIn("System.State", fields)
        self.assertNotIn("System.Reason", fields)

    def test_a_long_summary_is_shortened_and_kept_in_system_info(self):
        long_one = dict(DEFECT, name="Sign-in " + "very " * 80 + "long")
        fields = mapping.bug_fields_from_alm(long_one, "A")
        self.assertLessEqual(len(fields["System.Title"]), 255)
        self.assertTrue(fields["System.Title"].endswith("..."))
        self.assertIn("Full ALM summary:", fields["Microsoft.VSTS.TCM.SystemInfo"])

    def test_a_defect_with_no_summary_still_gets_a_title(self):
        fields = mapping.bug_fields_from_alm(dict(DEFECT, name=None), "A")
        self.assertIn("no summary in ALM", fields["System.Title"])

    def test_a_field_nobody_has_identified_yet_is_still_carried(self):
        """ALM's custom fields are numbered user-01..user-25 and several hold real data (Screen, Tested on Browser,
        Tested in Build). We do not know which is which yet, so they are carried under their own name rather than
        dropped: losing nothing is the point of a migration."""
        defect = dict(DEFECT, **{"user-07": "CPT_Support Doc", "user-09": "IE 8"})
        info = mapping.bug_fields_from_alm(defect, "A")["Microsoft.VSTS.TCM.SystemInfo"]
        self.assertIn("ALM user-07: CPT_Support Doc", info)
        self.assertIn("ALM user-09: IE 8", info)

    def test_alm_plumbing_is_not_carried(self):
        defect = dict(DEFECT, **{"ver-stamp": "45", "has-linkage": "N", "cycle-id": "7", "to-mail": "someone"})
        info = mapping.bug_fields_from_alm(defect, "A")["Microsoft.VSTS.TCM.SystemInfo"]
        for noise in ("ver-stamp", "has-linkage", "cycle-id", "to-mail"):
            self.assertNotIn(noise, info)

    def test_the_comment_thread_and_the_alm_assignee_are_carried(self):
        defect = dict(DEFECT, owner="zhangman", **{"dev-comments": "<html>Mandy Zhang: root cause</html>"})
        info = mapping.bug_fields_from_alm(defect, "A")["Microsoft.VSTS.TCM.SystemInfo"]
        self.assertIn("Assigned to in ALM: zhangman", info)
        self.assertIn("Comments: <html>Mandy Zhang: root cause</html>", info)

    def test_a_field_with_its_own_ado_home_is_not_repeated_in_system_info(self):
        info = mapping.bug_fields_from_alm(DEFECT, "A")["Microsoft.VSTS.TCM.SystemInfo"]
        self.assertNotIn("Sign-in page shows the wrong message", info)      # the summary is the Title
        self.assertNotIn("<html>steps</html>", info)                        # the description is Repro Steps

    def test_an_embedded_screenshot_points_at_the_uploaded_attachment(self):
        """ALM's placeholder resolves nowhere outside ALM, so the picture would be missing from the text."""
        html = ('<html><body>See this: <img src="file://[IMAGE_BASE_PATH_PLACEHOLDER]RichContentImage_1_1.PNG" '
                'width="804" /></body></html>')
        fields = mapping.bug_fields_from_alm(
            dict(DEFECT, description=html), "A",
            image_urls={"RichContentImage_1_1.PNG": "https://dev.azure.com/demo/_apis/wit/attachments/abc"})
        steps = fields["Microsoft.VSTS.TCM.ReproSteps"]
        self.assertIn('src="https://dev.azure.com/demo/_apis/wit/attachments/abc"', steps)
        self.assertNotIn("IMAGE_BASE_PATH_PLACEHOLDER", steps)

    def test_pictures_embedded_in_the_comments_are_rewritten_too(self):
        comments = '<html><img src="file://[IMAGE_BASE_PATH_PLACEHOLDER]shot.PNG" /></html>'
        fields = mapping.bug_fields_from_alm(dict(DEFECT, **{"dev-comments": comments}), "A",
                                             image_urls={"shot.PNG": "https://x/1"})
        self.assertIn('src="https://x/1"', fields["Microsoft.VSTS.TCM.SystemInfo"])

    def test_an_attachment_that_is_not_in_the_text_changes_nothing(self):
        html = "<html><body>no pictures here</body></html>"
        fields = mapping.bug_fields_from_alm(dict(DEFECT, description=html), "A",
                                             image_urls={"20382.docx": "https://x/1"})
        self.assertEqual(fields["Microsoft.VSTS.TCM.ReproSteps"], html)

    def test_a_dry_run_has_no_urls_and_leaves_the_text_alone(self):
        html = '<html><img src="file://[IMAGE_BASE_PATH_PLACEHOLDER]shot.PNG" /></html>'
        fields = mapping.bug_fields_from_alm(dict(DEFECT, description=html), "A", image_urls=None)
        self.assertEqual(fields["Microsoft.VSTS.TCM.ReproSteps"], html)

    def test_an_unmapped_severity_is_left_out_rather_than_invented(self):
        fields = mapping.bug_fields_from_alm(dict(DEFECT, severity="9-Unheard Of"), "A")
        self.assertNotIn("Microsoft.VSTS.Common.Severity", fields)


if __name__ == "__main__":
    unittest.main()


# ALM's real comment markup, with invented people: each comment opens with a bold "Name <user>, date:" header, and
# every comment after the first is preceded by a bold line of underscores INSIDE the same <div> as the end of the one
# before -- which is what makes a naive split leave broken tags behind.
SEP = ('<font face="Arial"><span dir="ltr"><br /></span></font>'
       '<font face="Arial" color="#000080"><span dir="ltr"><b>________________________________________</b></span></font>'
       '<font face="Arial"><span dir="ltr"><br /></span></font>')


def header(who, user, day):
    return (f'<font face="Arial" color="#000080"><span dir="ltr"><b>{who} &lt;{user}&gt;, {day}:</b></span></font>')


def words(text):
    return f'<font face="Arial"><span dir="ltr"> {text}</span></font>'


THREAD = ('<html><body>\n<div align="left" style="min-height:9pt"></div>\n'
          f'<div align="left">{header("Ann Lee", "leea", "9/1/2026")}{words("First note.")}\n</div>\n'
          f'<div align="left">{SEP}{header("Bo Chen", "chenb", "9/2/2026")}{words("Second, with a picture.")}\n</div>\n'
          '<div align="left"><img src="file://[IMAGE_BASE_PATH_PLACEHOLDER]shot.png" width="10" /></div>\n'
          f'<div align="left">{SEP}{header("Ann Lee", "leea", "9/3/2026")}{words("Third.")}\n</div>\n</body></html>')


class SplittingTheCommentThread(unittest.TestCase):
    def setUp(self):
        self.comments = mapping.split_alm_comments(THREAD)

    def test_one_comment_per_alm_header_oldest_first(self):
        self.assertEqual([mapping.comment_header_text(c) for c in self.comments],
                         ["Ann Lee <leea>, 9/1/2026", "Bo Chen <chenb>, 9/2/2026", "Ann Lee <leea>, 9/3/2026"])

    def test_each_comment_keeps_its_own_text_and_only_its_own(self):
        first, second, third = self.comments
        self.assertIn("First note.", first)
        self.assertNotIn("Second", first)
        self.assertIn("Second, with a picture.", second)
        self.assertIn("Third.", third)

    def test_a_picture_stays_with_the_comment_it_follows(self):
        self.assertEqual(["shot.png" in c for c in self.comments], [False, True, False])

    def test_the_underscore_separators_are_dropped(self):
        self.assertFalse(any("_____" in c for c in self.comments))

    def test_every_piece_nests_properly_and_has_no_page_wrapper(self):
        """Counting is not enough: '</div> ... <div>' balances by count and is still broken, so walk the tags."""
        import re
        for comment in self.comments:
            depth = 0
            for tag in re.findall(r"<div\b[^>]*>|</div>", comment):
                depth += -1 if tag.startswith("</") else 1
                self.assertGreaterEqual(depth, 0, f"closes a div it never opened: {comment}")
            self.assertEqual(depth, 0, f"leaves a div open: {comment}")
            self.assertFalse(comment.rstrip().endswith('<div align="left">'), comment)
            self.assertNotIn("<html", comment)
            self.assertNotIn("<body", comment)

    def test_a_thread_without_alm_headers_comes_back_whole(self):
        self.assertEqual(len(mapping.split_alm_comments("<html><body><div>Just a note.</div></body></html>")), 1)

    def test_an_empty_thread_is_no_comments(self):
        self.assertEqual(mapping.split_alm_comments(""), [])
        self.assertEqual(mapping.split_alm_comments("<html><body><div></div></body></html>"), [])

    def test_text_written_before_the_first_header_is_kept_rather_than_lost(self):
        comments = mapping.split_alm_comments(f"<div>An early note with no author.</div>{THREAD}")
        self.assertEqual(len(comments), 4)
        self.assertEqual(mapping.comment_header_text(comments[0]), "")
        self.assertIn("An early note", comments[0])


class PostingAComment(unittest.TestCase):
    def test_a_comment_goes_to_the_work_items_comments_endpoint(self):
        target, opener = ado_session({"/_apis/wit/workItems/5/comments": {"id": 1}})
        self.assertEqual(target.add_comment(5, "<p>hello</p>"), 1)
        call = opener.calls[-1]
        self.assertTrue(call["path"].endswith("/Demo/_apis/wit/workItems/5/comments"))
        self.assertIn("api-version=7.1-preview.4", call["url"])
        self.assertEqual(json.loads(call["body"]), {"text": "<p>hello</p>"})

    def test_a_dry_run_posts_nothing_but_still_counts(self):
        target, opener = ado_session(dry_run=True, token=None)
        self.assertIsNone(target.add_comment(5, "x"))
        self.assertEqual(opener.calls, [])
        self.assertEqual(target.comments_posted, 1)

    def test_a_server_that_rejects_the_newer_preview_gets_the_older_one(self):
        target, opener = ado_session({"/_apis/wit/workItems/5/comments": {"id": 2}})
        real = target.request

        def refuse_the_newer(method, url, body=None, content_type="application/json"):
            if "7.1-preview.4" in url:
                raise ado.AdoError("api-version not supported")
            return real(method, url, body, content_type)
        target.request = refuse_the_newer
        self.assertEqual(target.add_comment(5, "x"), 2)
        self.assertIn("api-version=7.0-preview.3", opener.calls[-1]["url"])


class CommentsToTheDiscussion(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.ledger = Ledger(os.path.join(self.dir.name, "ledger.jsonl"))
        self.source, _ = session_with({
            "/qcbin/rest/domains/D/projects/P/defects/19548/attachments":
                {"entities": [entity(name="shot.png", **{"file-size": "9"})]},
            "/qcbin/rest/domains/D/projects/P/defects/19548/attachments/shot.png": b"123456789"})
        self.defect = dict(DEFECT, **{"dev-comments": THREAD})

    def run_with(self, answers=None, errors=None, flag=True):
        target, opener = ado_session(dict({
            "/_apis/wit/attachments": {"url": "https://dev.azure.com/demo/_apis/wit/att/abc"},
            "/_apis/wit/workitems/$Bug": {"id": 77},
            "/_apis/wit/workItems/77/comments": {"id": 1}}, **(answers or {})), errors)
        result = migration.migrate_defect(self.defect, self.source, target, "A", self.ledger,
                                          comments_to_discussion=flag)
        posted = [json.loads(c["body"])["text"] for c in opener.calls if c["path"].endswith("/comments")]
        return result, posted

    def test_each_alm_comment_becomes_one_discussion_comment_in_order(self):
        result, posted = self.run_with()
        self.assertEqual((result.work_item_id, result.comments), (77, 3))
        self.assertEqual(len(posted), 3)
        self.assertTrue(posted[0].startswith("<p><i>From ALM defect 19548, comment 1 of 3</i></p>"))
        self.assertIn("Ann Lee &lt;leea&gt;, 9/1/2026", posted[0])
        self.assertIn("Third.", posted[2])

    def test_the_picture_in_a_comment_points_at_the_uploaded_attachment(self):
        _result, posted = self.run_with()
        self.assertIn('src="https://dev.azure.com/demo/_apis/wit/att/abc"', posted[1])
        self.assertNotIn("IMAGE_BASE_PATH_PLACEHOLDER", "".join(posted))

    def test_system_info_points_to_the_discussion_instead_of_repeating_it(self):
        result, _posted = self.run_with()
        system_info = result.fields["Microsoft.VSTS.TCM.SystemInfo"]
        self.assertIn("Comments: in the Discussion (3 comments from ALM)", system_info)
        self.assertNotIn("First note.", system_info)

    def test_a_comment_that_fails_leaves_the_bug_created_and_recorded(self):
        result, _posted = self.run_with(errors={"/_apis/wit/workItems/77/comments": 500})
        self.assertEqual(result.work_item_id, 77)
        self.assertEqual(result.failed, "")
        self.assertIn("only 0 of 3 comments posted", result.comment_error)
        self.assertIn("19548", self.ledger)          # so a re-run cannot create the Bug a second time

    def test_without_the_flag_nothing_changes(self):
        result, posted = self.run_with(flag=False)
        self.assertEqual(posted, [])
        self.assertEqual(result.comments, 0)
        self.assertIn("First note.", result.fields["Microsoft.VSTS.TCM.SystemInfo"])

    def test_a_dry_run_counts_the_comments_and_shows_their_headers(self):
        target, opener = ado_session(dry_run=True, token=None)
        result = migration.migrate_defect(self.defect, self.source, target, "A", None, comments_to_discussion=True)
        self.assertEqual(result.comments, 3)
        self.assertEqual(result.comment_headers[1], "Bo Chen <chenb>, 9/2/2026")
        self.assertFalse(any(c["path"].endswith("/comments") for c in opener.calls))
