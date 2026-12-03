"""Runs the Azure DevOps side of an upload on a background thread, so the window never freezes while it waits.

Messages:
    ("plans", [(id, name)])                 ("suites", plan id, [(id, name, depth, parent)])
    ("suite made", plan id, suite id)       ("case", sheet, i, n, CaseResult)
    ("sheet", Run)                          ("done", create)
    ("problem", text)                       something the person can act on (a refused token, a missing path)
    ("error", traceback text)               something unexpected

No tkinter here, so it is tested without a window. The engine is uploader.upload, the same as the command line's.
"""
import json
import os
import queue
import threading
import traceback

from defects import ado
from uploader.testplans import TestPlans
from uploader.upload import Uploader

from .paths import HERE, ROOT

LEDGER_FILE = os.path.join(ROOT, "reports", "uploaded_test_cases.jsonl")
REMEMBERED_FILE = os.path.join(HERE, "upload_settings.json")     # last plan and suite; nothing secret


def ado_session(connection, token, create):
    return ado.AdoSession(connection.ado_config(), token=token, dry_run=not create)


def remembered():
    try:
        with open(REMEMBERED_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def remember(**choices):
    try:
        with open(REMEMBERED_FILE, "w", encoding="utf-8") as fh:
            json.dump(choices, fh, indent=1)
    except OSError:
        pass


class UploadRunner:
    def __init__(self, connection, token, session_factory=ado_session, ledger_file=LEDGER_FILE):
        self.connection, self.token = connection, token
        self.session_factory, self.ledger_file = session_factory, ledger_file
        self.messages = queue.Queue()
        self.busy = False

    def pending(self):
        try:
            while True:
                yield self.messages.get_nowait()
        except queue.Empty:
            return

    def _thread(self, work, *args):
        self.busy = True

        def run():
            try:
                work(*args)
            except ado.AdoError as e:
                self.messages.put(("problem", str(e)))
            except Exception:
                self.messages.put(("error", traceback.format_exc()))
            finally:
                self.busy = False
        threading.Thread(target=run, daemon=True).start()

    def _api(self, create=False):
        return TestPlans(self.session_factory(self.connection, self.token, create))

    # ----- asking -----
    def load_plans(self):
        self._thread(lambda: self.messages.put(("plans", self._api().plans())))

    def load_suites(self, plan_id):
        self._thread(lambda: self.messages.put(("suites", plan_id, self._api().suites(plan_id))))

    def make_suite(self, plan_id, parent_id, name):
        def work():
            suite_id = self._api(create=True).create_suite(plan_id, parent_id, name)
            self.messages.put(("suite made", plan_id, suite_id))
            self.messages.put(("suites", plan_id, self._api().suites(plan_id)))
        self._thread(work)

    # ----- uploading -----
    def upload(self, path, sheets, plan_id, suite_id, create, every_sheet):
        """`sheets` into `suite_id`; with `every_sheet`, each sheet into its own suite under `suite_id`."""
        def work():
            session = self.session_factory(self.connection, self.token, create)
            current = {"sheet": ""}
            uploader = Uploader(session, ledger_path=self.ledger_file if create else None,
                                progress=lambda i, n, result: self.messages.put(("case", current["sheet"], i, n, result)))
            for sheet in sheets:
                current["sheet"] = sheet
                target = uploader.suite_for_sheet(plan_id, suite_id, sheet, create) if every_sheet else suite_id
                self.messages.put(("sheet", uploader.run(path, sheet, plan_id, target, create=create)))
            if every_sheet and create:
                self.messages.put(("suites", plan_id, uploader.api.suites(plan_id)))
            self.messages.put(("done", create))
        self._thread(work)
