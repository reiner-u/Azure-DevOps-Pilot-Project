"""The ALM Defect Converter tab: its settings, the background runner, and (where tkinter and a screen exist) the tab.

Everything runs against fakes: no ALM, no Azure DevOps, no work item created. The settings and the runner have no
tkinter in them, so the rules that matter -- the token is never saved, a bad Area Path stops a Create before anything
is made, an expired cookie is explained -- are proved even on a machine without a screen.
"""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

import _paths  # noqa: F401
from converter import area
from converter_ui import defect_settings
from converter_ui.defect_runner import DefectRunner, defect_details, run_summary
from defects import ado, alm, credential_store
from test_ado import AdoFakeOpener
from test_alm import entity, session_with

try:
    import tkinter
    tkinter.Tk().destroy()
    HAVE_TK = True
except Exception:
    HAVE_TK = False


from gui_fixtures import FakeStore, isolate_window, without_ado_pat      # noqa: E402,F401


def settings(**changes):
    values = dict(ado_url="https://dev.azure.com/demo", ado_project="Demo", alm_id_field="Custom.ALMID",
                  alm_url="https://alm.example", alm_domain="D", alm_project="P", cookie_file="",
                  area_rest="Team\\Pilot", iteration_rest="", limit="10")
    values.update(changes)
    return defect_settings.DefectSettings(**values)


class TheSettings(unittest.TestCase):
    def test_the_paths_start_from_the_ado_project(self):
        s = settings(iteration_rest="Sprint 1")
        self.assertEqual(s.area_path(), "Demo\\Team\\Pilot")
        self.assertEqual(s.iteration_path(), "Demo\\Sprint 1")

    def test_the_project_typed_at_the_start_of_a_path_is_not_repeated(self):
        self.assertEqual(settings(area_rest="Demo\\Team").area_path(), "Demo\\Team")
        self.assertEqual(settings(area_rest="demo/Team/").area_path(), "Demo\\Team")

    def test_a_blank_iteration_is_not_set_at_all(self):
        self.assertEqual(settings(iteration_rest="  ").iteration_path(), "")

    def test_a_blank_area_means_the_project_itself(self):
        self.assertEqual(settings(area_rest="").area_path(), "Demo")

    def test_without_a_project_the_configured_root_is_used(self):
        self.assertEqual(settings(ado_project="").root, area.ROOT)

    def test_the_alm_search_combines_every_box_that_is_filled(self):
        s = settings(status="Closed", module="Login", defect_ids="47696, 46705")
        self.assertEqual(s.alm_query(), "{status['Closed']; user-12['Login']; id[47696 OR 46705]}")
        self.assertIsNone(settings().alm_query())

    def test_a_dry_run_needs_only_alm(self):
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".txt") as fh:
            fh.write("QCSession=abc")
        self.addCleanup(os.remove, fh.name)
        s = settings(ado_url="", ado_project="", cookie_file=fh.name)
        self.assertEqual(s.problems(create=False, token=""), [])

    def test_create_needs_a_token_the_alm_id_field_and_the_ado_project(self):
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".txt") as fh:
            fh.write("QCSession=abc")
        self.addCleanup(os.remove, fh.name)
        problems = " ".join(settings(ado_project="", alm_id_field="", cookie_file=fh.name).problems(True, ""))
        self.assertIn("Azure DevOps organisation URL and project", problems)
        self.assertIn("ALM ID field", problems)
        self.assertIn("personal access token", problems)

    def test_bad_boxes_are_named(self):
        problems = " ".join(settings(cookie_file="/no/such/file.txt", defect_ids="12, abc", limit="0").problems(False, ""))
        self.assertIn("No ALM cookie file", problems)
        self.assertIn("'abc' is not a defect ID", problems)
        self.assertIn("How many", problems)

    def test_saved_and_read_back_including_the_ticks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "defect_settings.json")
            defect_settings.save(settings(comments_to_discussion=True, with_attachments=False, limit="25"), path)
            back = defect_settings.load(path)
            self.assertEqual((back.comments_to_discussion, back.with_attachments, back.limit), (True, False, "25"))
            self.assertEqual(back.area_rest, "Team\\Pilot")

    def test_the_token_is_never_written(self):
        """There is no token field to save. This test fails if anyone ever adds one."""
        names = [f.name for f in defect_settings.fields(defect_settings.DefectSettings)]
        self.assertFalse([n for n in names if "token" in n or "pat" == n or "password" in n or "secret" in n])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "defect_settings.json")
            defect_settings.save(settings(), path)
            with open(path, encoding="utf-8") as fh:
                self.assertNotIn("token", fh.read().lower())

    def test_a_damaged_file_gives_the_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "defect_settings.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{not json")
            self.assertEqual(defect_settings.load(path).limit, "10")


# ----- the runner ------------------------------------------------------------------------------------------------------
DEFECTS = {"entities": [entity(id="501", name="First", status="Closed", severity="2-High", attachment="N"),
                        entity(id="502", name="Second", status="Closed", severity="3-Medium", attachment="N")],
           "TotalResults": 2}
ADO_CONFIG = ado.AdoConfig(base_url="https://dev.azure.com/demo", project="Demo", alm_id_field="Custom.ALMID")


class Runs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger_file = os.path.join(self.tmp.name, "reports", "migrated_defects.jsonl")
        self.alm_asked = False

    def alm_factory(self, answers=None):
        def make(_settings):
            self.alm_asked = True
            session, _ = session_with(answers or {"/qcbin/rest/domains/D/projects/P/defects": DEFECTS})
            return session
        return make

    def ado_factory(self, answers=None, errors=None):
        self.ado_opener = AdoFakeOpener(dict({"/_apis/wit/workitems/$Bug": {"id": 900},
                                              "/_apis/wit/wiql": {"workItems": []}}, **(answers or {})), errors)
        return lambda _settings, token, create: ado.AdoSession(ADO_CONFIG, token=token or None,
                                                               opener=self.ado_opener, dry_run=not create)

    def run_to_the_end(self, s, token, create, alm_factory=None, ado_factory=None):
        runner = DefectRunner()
        runner.start(s, token, create, alm_factory or self.alm_factory(), ado_factory or self.ado_factory(),
                     ledger_file=self.ledger_file)
        messages, started = [], time.time()
        while time.time() - started < 20:
            messages += list(runner.pending())
            if messages and messages[-1][0] in ("done", "stopped", "error"):
                return messages
            time.sleep(0.01)
        self.fail(f"the run never finished: {messages}")

    def test_a_dry_run_reports_each_defect_and_sends_nothing(self):
        messages = self.run_to_the_end(settings(), "", create=False)
        kinds = [m[0] for m in messages]
        self.assertEqual(kinds, ["found", "defect", "defect", "done"])
        self.assertEqual(messages[0][1], 2)
        self.assertEqual(self.ado_opener.calls, [])
        summary = messages[-1][2]
        self.assertEqual((summary["defects"], summary["created"]), (2, 0))

    def test_create_puts_the_iteration_on_the_bug(self):
        messages = self.run_to_the_end(settings(iteration_rest="Sprint 1", limit="1"), "pat", create=True)
        result = [m for m in messages if m[0] == "defect"][0][3]
        self.assertEqual(result.work_item_id, 900)
        self.assertEqual(result.fields["System.IterationPath"], "Demo\\Sprint 1")
        self.assertEqual(result.fields["System.AreaPath"], "Demo\\Team\\Pilot")
        self.assertTrue(os.path.exists(self.ledger_file))

    def test_a_missing_area_path_stops_a_create_before_alm_is_even_asked(self):
        ado_factory = self.ado_factory(errors={"/_apis/wit/classificationnodes/Areas/Team/Pilot": 404})
        messages = self.run_to_the_end(settings(), "pat", create=True, ado_factory=ado_factory)
        self.assertEqual(messages[-1][0], "stopped")
        self.assertIn("Area Path 'Demo\\\\Team\\\\Pilot' does not exist", messages[-1][1])
        self.assertIn("Nothing was created", messages[-1][1])
        self.assertFalse(self.alm_asked)
        self.assertFalse(any(c["path"].endswith("$Bug") for c in self.ado_opener.calls))

    def test_a_dry_run_with_a_token_warns_about_a_missing_path_but_carries_on(self):
        # the path travels quoted, so the space arrives as %20
        ado_factory = self.ado_factory(errors={"/_apis/wit/classificationnodes/Iterations/Sprint%209": 404})
        messages = self.run_to_the_end(settings(iteration_rest="Sprint 9"), "pat", create=False, ado_factory=ado_factory)
        self.assertEqual(messages[-1][0], "done")
        self.assertIn("Iteration Path", messages[0][2][0])

    def test_an_expired_cookie_is_explained(self):
        def expired(_settings):
            raise alm.AlmError("GET /qcbin/rest/... -> HTTP 401 Unauthorized")
        messages = self.run_to_the_end(settings(), "", create=False, alm_factory=expired)
        self.assertEqual(messages[-1][0], "stopped")
        self.assertIn("cookie has most likely expired", messages[-1][1])

    def test_a_web_page_cookie_is_explained_as_such(self):
        named = b"<?xml version='1.0'?><AuthenticationInfo><Username>a.tester</Username></AuthenticationInfo>"

        def web_page_cookie(_settings):
            session, _ = session_with({"/qcbin/v2/rest/is-authenticated": named},
                                      {"/qcbin/rest/domains/D/projects/P/defects": 401})
            return session.use_cookie_header("QCSession-d2Vi=x")
        messages = self.run_to_the_end(settings(), "", create=False, alm_factory=web_page_cookie)
        self.assertEqual(messages[-1][0], "stopped")
        self.assertIn("no session for the project's data", messages[-1][1])
        self.assertIn("defects?page-size=1&login-form-required=y", messages[-1][1])

    def test_texts_for_the_window(self):
        messages = self.run_to_the_end(settings(limit="1"), "pat", create=True)
        result = [m for m in messages if m[0] == "defect"][0][3]
        details = defect_details(result)
        self.assertIn("ALM defect 501: created -> work item 900", details)
        self.assertIn("System.AreaPath: Demo\\Team\\Pilot", details)
        self.assertTrue(run_summary(messages[-1][2], True).startswith("Created 1, 0 skipped, 0 failed"))


class ThePathCheck(unittest.TestCase):
    def test_the_project_is_dropped_and_each_part_is_quoted(self):
        opener = AdoFakeOpener({})
        session = ado.AdoSession(ADO_CONFIG, token="pat", opener=opener, dry_run=False)
        self.assertTrue(session.path_exists("Areas", "Demo\\OSAP\\OSAP Pilot Project"))
        self.assertTrue(opener.calls[-1]["url"].split("?")[0].endswith(
            "/Demo/_apis/wit/classificationnodes/Areas/OSAP/OSAP%20Pilot%20Project"))

    def test_only_a_404_means_missing(self):
        opener = AdoFakeOpener({}, {"/_apis/wit/classificationnodes/Areas/Gone": 404,
                                    "/_apis/wit/classificationnodes/Areas/Locked": 401})
        session = ado.AdoSession(ADO_CONFIG, token="pat", opener=opener, dry_run=False)
        self.assertFalse(session.path_exists("Areas", "Demo\\Gone"))
        with self.assertRaises(ado.AdoError):
            session.path_exists("Areas", "Demo\\Locked")


class FindingTheToken(unittest.TestCase):
    def setUp(self):
        without_ado_pat(self)

    def test_ado_pat_wins_because_setting_it_is_a_choice_for_this_session(self):
        os.environ["ADO_PAT"] = "from-env"
        self.assertEqual(ado.find_token(FakeStore("kept")), ("from-env", "ADO_PAT"))

    def test_otherwise_the_kept_token(self):
        self.assertEqual(ado.find_token(FakeStore("kept")), ("kept", "Windows Credential Manager"))

    def test_nothing_anywhere(self):
        self.assertEqual(ado.find_token(FakeStore()), (None, None))

    def test_a_store_that_breaks_is_the_same_as_an_empty_one(self):
        class Broken(FakeStore):
            def load(self):
                raise OSError("no")
        self.assertEqual(ado.find_token(Broken()), (None, None))


@unittest.skipUnless(sys.platform == "win32", "Windows Credential Manager only exists on Windows")
class TheRealCredentialManager(unittest.TestCase):
    """The one test that touches the real store, under its own name, and removes what it wrote."""
    TARGET = "ADO Migration Tool/unit test entry (safe to delete)"
    OLD = "ADO Test Converter/unit test entry (safe to delete)"

    def setUp(self):
        self.addCleanup(credential_store.forget, self.TARGET, (self.OLD,))

    def test_kept_read_back_and_removed(self):
        credential_store.save("  not-a-real-token-123  ", self.TARGET)
        self.assertEqual(credential_store.load(self.TARGET), "not-a-real-token-123")
        credential_store.save("replaced-456", self.TARGET)
        self.assertEqual(credential_store.load(self.TARGET), "replaced-456")
        self.assertTrue(credential_store.forget(self.TARGET))
        self.assertIsNone(credential_store.load(self.TARGET))
        self.assertFalse(credential_store.forget(self.TARGET))

    def test_a_token_under_the_old_name_is_moved_to_the_new_one(self):
        """The tool was renamed on Dec 8, 2026; a token saved by an older version must not be lost."""
        credential_store.save("kept-by-old-version", self.OLD)
        self.assertEqual(credential_store.load(self.TARGET, (self.OLD,)), "kept-by-old-version")
        self.assertEqual(credential_store.load(self.TARGET, ()), "kept-by-old-version")     # now under the new name
        self.assertIsNone(credential_store.load(self.OLD, ()))                              # and gone from the old one

    def test_the_new_name_wins_over_the_old_one(self):
        credential_store.save("new", self.TARGET)
        credential_store.save("old", self.OLD)
        self.assertEqual(credential_store.load(self.TARGET, (self.OLD,)), "new")

    def test_forget_removes_both_names(self):
        credential_store.save("new", self.TARGET)
        credential_store.save("old", self.OLD)
        self.assertTrue(credential_store.forget(self.TARGET, (self.OLD,)))
        self.assertIsNone(credential_store.load(self.OLD, ()))
        self.assertIsNone(credential_store.load(self.TARGET, ()))

    def test_an_empty_token_is_refused(self):
        with self.assertRaises(credential_store.CredentialStoreError):
            credential_store.save("   ", self.TARGET)


# ----- the tab itself ------------------------------------------------------------------------------------------------
@unittest.skipUnless(HAVE_TK, "needs tkinter and a screen")
class TheTab(unittest.TestCase):
    """Since Dec 3 the connection details and the token are on the Connections tab (tested in test_connections.py);
    this tab reads the saved ones from there."""

    def setUp(self):
        from converter_ui.app import App
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = isolate_window(self, self.tmp.name)
        self.app = App()
        self.addCleanup(self.app.destroy)
        self.app.withdraw()
        self.tab = self.app.defects

    def connect(self, **values):
        """Fill in the Connections tab and Save, as a person would."""
        for name, value in values.items():
            self.app.connections.vars[name].set(value)
        self.app.connections.save()

    def test_the_two_buttons(self):
        self.assertEqual([b.cget("text") for b in self.tab.buttons],
                         ["Dry run (sends nothing)", "Create Bugs in Azure DevOps"])

    def test_it_has_no_connection_boxes_of_its_own(self):
        for name in defect_settings.CONNECTION_FIELDS:
            self.assertNotIn(name, self.tab.vars)

    def test_the_fixed_part_of_both_paths_follows_the_saved_project(self):
        self.connect(ado_project="Another Project")
        self.app.update()
        self.assertEqual([r.cget("text") for r in self.tab.roots], ["Another Project \\", "Another Project \\"])

    def test_a_run_uses_what_is_saved_not_what_is_half_typed(self):
        self.connect(ado_project="Saved Project")
        self.app.connections.vars["ado_project"].set("Typed But Not Saved")
        self.assertEqual(self.tab.settings().ado_project, "Saved Project")

    def test_a_dry_run_through_the_real_tab(self):
        runs = Runs()
        runs.setUp()
        self.addCleanup(runs.tmp.cleanup)
        cookie = os.path.join(self.tmp.name, "cookie.txt")
        with open(cookie, "w", encoding="utf-8") as fh:
            fh.write("QCSession=abc")
        self.connect(ado_url="https://dev.azure.com/demo", ado_project="Demo", alm_url="https://alm.example",
                     alm_domain="D", alm_project="P", cookie_file=cookie)
        self.tab.vars["limit"].set("10")
        self.tab.factories = dict(alm_factory=runs.alm_factory(), ado_factory=runs.ado_factory(),
                                  ledger_file=runs.ledger_file)
        self.tab.start(create=False)
        started = time.time()
        while self.tab.busy and time.time() - started < 20:
            self.app.update()
            time.sleep(0.02)
        self.assertFalse(self.tab.busy)
        self.assertEqual(self.tab.tree.get_children(), ("501", "502"))
        self.assertTrue(self.tab.status.cget("text").startswith("Dry run: 2 found, nothing sent, 2 would be created"))
        self.tab.tree.selection_set("501")
        self.app.update()
        self.assertIn("ALM defect 501: would be created", self.tab.details.get("1.0", "end"))
        self.assertTrue(os.path.exists(defect_settings.SETTINGS_FILE))     # saved when the run started

    def test_the_whole_window_still_fits_a_laptop(self):
        self.app.update()
        self.assertLessEqual(self.app.winfo_reqheight(), 853 - 110)


