"""The Connections tab: its settings file, Test connection, Save / Discard changes / Remove saved token, and the Upload
to ADO window it unlocks. Against fakes only: no real Credential Manager, no server."""
import json
import os
import tempfile
import time
import unittest

import _paths  # noqa: F401
import fixtures
from converter.convert import convert
from converter_ui import connection_checks, connection_settings, upload_runner
from defects import ado
from gui_fixtures import FakeStore, isolate_window, without_ado_pat
from test_upload import AREA, FakeAdo

try:
    import tkinter
    tkinter.Tk().destroy()
    HAVE_TK = True
except Exception:
    HAVE_TK = False

GOOD = dict(ado_url="https://dev.azure.com/demo", ado_project="Demo")


def connection(**changes):
    return connection_settings.ConnectionSettings(**{**GOOD, **changes})


def fake_session(fake):
    return lambda settings, token, *rest: ado.AdoSession(settings.ado_config() if hasattr(settings, "ado_config") else
                                                         settings, token=token, opener=fake, dry_run=False)


class TheSettingsFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "connection_settings.json")
        self.old = os.path.join(self.tmp.name, "defect_settings.json")
        real = connection_settings.OLD_DEFECT_SETTINGS_FILE
        connection_settings.OLD_DEFECT_SETTINGS_FILE = self.old
        self.addCleanup(setattr, connection_settings, "OLD_DEFECT_SETTINGS_FILE", real)

    def test_saved_and_read_back(self):
        connection_settings.save(connection(alm_domain="OSAP"), self.path)
        back = connection_settings.load(self.path)
        self.assertEqual((back.ado_project, back.alm_domain), ("Demo", "OSAP"))

    def test_first_use_takes_over_what_the_defects_tab_used_to_keep(self):
        with open(self.old, "w", encoding="utf-8") as fh:
            json.dump({"ado_url": "https://dev.azure.com/old", "ado_project": "Old Project", "limit": "10"}, fh)
        back = connection_settings.load(self.path)
        self.assertEqual((back.ado_url, back.ado_project), ("https://dev.azure.com/old", "Old Project"))

    def test_there_is_no_token_field_to_save(self):
        names = [f.name for f in connection_settings.fields(connection_settings.ConnectionSettings)]
        self.assertFalse([n for n in names if "token" in n or n == "pat" or "password" in n or "secret" in n])

    def test_what_is_missing_is_named(self):
        self.assertIn("Save a personal access token", " ".join(connection(ado_project="").ado_problems("")))
        self.assertEqual(connection().ado_problems("pat"), [])


class TestConnection(unittest.TestCase):
    def test_a_good_token_is_described_scope_by_scope(self):
        lines = connection_checks.check_ado(connection(), "pat", fake_session(FakeAdo()))
        texts = " ".join(t for _ok, t in lines)
        self.assertTrue(all(ok in (True, None) for ok, _t in lines), lines)
        self.assertIn("signed in as A Tester", texts)
        self.assertIn("Test Management: can read (2 test plans)", texts)
        self.assertIn("cannot be checked without creating something", texts)

    def test_a_token_without_test_management_is_told_what_to_add(self):
        fake = FakeAdo()
        fake.refuse_test_plans = True
        lines = connection_checks.check_ado(connection(), "pat", fake_session(fake))
        self.assertIn((False, "Test Management: refused. Give the token Test Management (Read & write) to upload test "
                              "cases."), lines)

    def test_no_token_and_no_project_are_said_plainly(self):
        self.assertFalse(connection_checks.check_ado(connection(), "", None)[0][0])
        self.assertFalse(connection_checks.check_ado(connection(ado_project=""), "pat", None)[0][0])

    def test_alm_is_optional(self):
        self.assertIsNone(connection_checks.check_alm(connection())[0][0])

    def alm_check(self, answers=None, errors=None):
        from test_alm import session_with
        session, _ = session_with(answers, errors)
        session.use_cookie_header("QCSession-d2Vi=x")
        settings = connection(alm_url="https://alm.example", alm_domain="D", alm_project="P", cookie_file="c.txt")
        return connection_checks.check_alm(settings, lambda _s: session)

    def test_a_web_page_cookie_is_not_called_expired(self):
        """Dec 11, 2026: the check said "expired" about a live cookie of the wrong kind."""
        named = b"<?xml version='1.0'?><AuthenticationInfo><Username>a.tester</Username></AuthenticationInfo>"
        [(ok, text)] = self.alm_check({"/qcbin/v2/rest/is-authenticated": named},
                                      {"/qcbin/rest/domains/D/projects/P/defects": 401})
        self.assertFalse(ok)
        self.assertIn("no session for the project's data", text)
        self.assertNotIn("expired", text)
        self.assertIn("defects?page-size=1&login-form-required=y", text)

    def test_an_expired_cookie_is_still_called_expired(self):
        [(ok, text)] = self.alm_check(errors={"/qcbin/rest/domains/D/projects/P/defects": 401,
                                              "/qcbin/v2/rest/is-authenticated": 401, "/qcbin/rest/is-authenticated": 401})
        self.assertFalse(ok)
        self.assertIn("ALM: The ALM cookie has expired", text)


class TheUploadRunner(unittest.TestCase):
    """The window's side of an upload, without a window."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        source = fixtures.simple_document(os.path.join(self.tmp.name, "src.xlsx"), fixtures.case(1), fixtures.case(2))
        self.workbook = os.path.join(self.tmp.name, "Doc_AzureDevOps_Import_V1.xlsx")
        convert(source, self.workbook, "Demo", area=AREA)
        self.fake = FakeAdo()
        self.runner = upload_runner.UploadRunner(connection(), "pat", session_factory=fake_session(self.fake),
                                                 ledger_file=os.path.join(self.tmp.name, "ledger.jsonl"))

    def messages(self):
        started = time.time()
        while (self.runner.busy or not self.runner.messages.qsize()) and time.time() - started < 10:
            time.sleep(0.01)
        time.sleep(0.05)
        return list(self.runner.pending())

    def test_plans_and_suites(self):
        self.runner.load_plans()
        self.assertEqual(self.messages(), [("plans", [(1, "Alpha plan"), (2, "Zeta plan")])])
        self.runner.load_suites(1)
        self.assertEqual(self.messages(), [("suites", 1, [(10, "Root", 0, None)])])

    def test_a_check_then_an_upload(self):
        self.runner.upload(self.workbook, ["Import"], 1, 10, create=False, every_sheet=False)
        kinds = [m[0] for m in self.messages()]
        self.assertEqual(kinds, ["case", "case", "sheet", "done"])
        self.assertEqual(self.fake.items, {})
        self.runner.upload(self.workbook, ["Import"], 1, 10, create=True, every_sheet=False)
        done = self.messages()
        self.assertEqual([m[4].status for m in done if m[0] == "case"], ["created", "created"])
        self.assertEqual(len(self.fake.suites[10]["cases"]), 2)

    def test_every_sheet_makes_a_suite_per_sheet(self):
        self.runner.upload(self.workbook, ["Import"], 1, 10, create=True, every_sheet=True)
        self.messages()
        made = [i for i, s in self.fake.suites.items() if s["name"] == "Import"]
        self.assertEqual(len(made), 1)
        self.assertEqual(len(self.fake.suites[made[0]]["cases"]), 2)

    def test_a_refused_token_becomes_a_problem_not_a_crash(self):
        self.fake.refuse_test_plans = True
        self.runner.load_plans()
        kind, text = self.messages()[0]
        self.assertEqual(kind, "problem")
        self.assertIn("Test Management", text)


@unittest.skipUnless(HAVE_TK, "needs tkinter and a screen")
class TheTab(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def open_app(self, store=None):
        from converter_ui.app import App
        self.store = isolate_window(self, self.tmp.name, store)
        app = App()
        self.addCleanup(app.destroy)
        app.withdraw()
        return app

    def test_save_keeps_the_token_and_says_so(self):
        app = self.open_app()
        tab = app.connections
        self.assertTrue(app.upload_button.instate(["disabled"]))
        tab.token.set("pasted-once")
        self.assertIn("Unsaved changes", tab.state_text.get())
        self.assertTrue(tab.save_button.instate(["!disabled"]))
        tab.save()
        self.assertEqual(self.store.token, "pasted-once")
        self.assertTrue(tab.state_text.get().startswith("Saved at "))
        self.assertIn("saved in Windows Credential Manager", tab.token_text.get())
        self.assertTrue(tab.save_button.instate(["disabled"]))
        self.assertTrue(app.upload_button.instate(["!disabled"]))        # the button follows the token

    def test_the_token_never_reaches_a_settings_file(self):
        app = self.open_app()
        app.connections.token.set("secret-value-789")
        app.connections.save()
        app.defects.save()
        for name in os.listdir(self.tmp.name):
            with open(os.path.join(self.tmp.name, name), encoding="utf-8") as fh:
                self.assertNotIn("secret-value-789", fh.read(), name)

    def test_discard_puts_the_boxes_back(self):
        app = self.open_app()
        tab = app.connections
        tab.vars["ado_project"].set("Saved")
        tab.save()
        tab.vars["ado_project"].set("Typo")
        tab.discard()
        self.assertEqual(tab.vars["ado_project"].get(), "Saved")
        self.assertEqual(tab.state_text.get(), "All changes saved.")

    def test_a_saved_token_is_there_next_time_and_can_be_removed(self):
        app = self.open_app(FakeStore("kept-token"))
        tab = app.connections
        self.assertEqual(tab.token.get(), "kept-token")
        self.assertEqual(tab.active_token(), "kept-token")
        from unittest import mock
        from converter_ui import connections_tab
        with mock.patch.object(connections_tab.messagebox, "askyesno", return_value=True):
            tab.remove_token()
        self.assertIsNone(self.store.token)
        self.assertEqual(tab.token.get(), "")
        self.assertIn("none saved", tab.token_text.get())
        self.assertTrue(app.upload_button.instate(["disabled"]))

    def test_without_a_credential_manager_the_token_lasts_the_session(self):
        app = self.open_app(FakeStore(available=False))
        app.connections.token.set("session-only")
        app.connections.save()
        self.assertEqual(app.connections.active_token(), "session-only")
        self.assertIn("until the tool closes", app.connections.token_text.get())

    def test_ado_pat_overrides_the_saved_token(self):
        app = self.open_app(FakeStore("kept-token"))
        os.environ["ADO_PAT"] = "from-environment"
        app.connections._refresh()
        self.assertEqual(app.connections.active_token(), "from-environment")
        self.assertIn("ADO_PAT", app.connections.token_text.get())

    def test_unsaved_changes_are_asked_about_before_a_run(self):
        from unittest import mock
        from converter_ui import connections_tab
        app = self.open_app()
        tab = app.connections
        tab.vars["ado_project"].set("Changed")
        with mock.patch.object(connections_tab.messagebox, "askyesnocancel", return_value=None):
            self.assertFalse(tab.ask_to_save("testing"))
        with mock.patch.object(connections_tab.messagebox, "askyesnocancel", return_value=True):
            self.assertTrue(tab.ask_to_save("testing"))
        self.assertEqual(tab.saved.ado_project, "Changed")

    def test_the_upload_window_end_to_end_against_the_fake(self):
        from converter_ui.upload_dialog import UploadDialog
        app = self.open_app()
        imports = os.path.join(self.tmp.name, "imports")
        os.makedirs(imports)
        source = fixtures.simple_document(os.path.join(self.tmp.name, "src.xlsx"), fixtures.case(1), fixtures.case(2))
        convert(source, os.path.join(imports, "Doc_AzureDevOps_Import_V1.xlsx"), "Demo", area=AREA)
        fake = FakeAdo()
        runner = upload_runner.UploadRunner(connection(), "pat", session_factory=fake_session(fake),
                                            ledger_file=os.path.join(self.tmp.name, "ledger.jsonl"))
        dialog = UploadDialog(app, imports, connection(), "pat", runner=runner)
        dialog.withdraw()

        def settle(condition):
            started = time.time()
            while not condition() and time.time() - started < 15:
                app.update()
                time.sleep(0.02)
        settle(lambda: dialog.plans)
        self.assertEqual(dialog.workbook.get(), "Doc_AzureDevOps_Import_V1.xlsx")
        self.assertEqual(dialog.chosen_sheets(), ["Import"])
        dialog.plan_box.current(0)
        dialog._plan_chosen()
        settle(lambda: dialog.suites)
        dialog.suite_box.current(0)
        dialog._buttons_ready()
        self.assertTrue(dialog.upload_button.instate(["!disabled"]))
        dialog.start(False)
        settle(lambda: "Dry run:" in dialog.status.cget("text") and not runner.busy)
        self.assertEqual(len(dialog.tree.get_children()), 2)
        self.assertEqual(fake.items, {})
        from unittest import mock
        from converter_ui import upload_dialog
        with mock.patch.object(upload_dialog.messagebox, "askyesno", return_value=True):
            dialog.start(True)
        settle(lambda: "created and read back" in dialog.status.cget("text") and not runner.busy)
        self.assertEqual(len(fake.items), 2)
        self.assertIn("2 created and read back", dialog.status.cget("text"))
        dialog.destroy()

    def test_the_window_still_fits_a_laptop(self):
        app = self.open_app()
        app.update_idletasks()
        self.assertLessEqual(app.winfo_reqheight(), 853 - 110)
        self.assertLessEqual(app.winfo_reqwidth(), 1040)


if __name__ == "__main__":
    unittest.main()
