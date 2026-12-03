"""What every window test needs: its own settings files and a fake Credential Manager, so no test reads or writes the
real ones, and ADO_PAT unset whatever the machine running the tests has set."""
import os
from unittest import mock


class FakeStore:
    """Stands in for Windows Credential Manager, so no test ever reads or writes the real one."""

    def __init__(self, token=None, available=True):
        self.token, self._available, self.saves = token, available, 0

    def available(self):
        return self._available

    def load(self):
        return self.token

    def save(self, token):
        self.token, self.saves = token.strip(), self.saves + 1

    def forget(self):
        had, self.token = self.token is not None, None
        return had


def without_ado_pat(test):
    patcher = mock.patch.dict(os.environ)
    patcher.start()
    test.addCleanup(patcher.stop)
    os.environ.pop("ADO_PAT", None)


def isolate_window(test, folder, store=None):
    """Point every settings file at `folder` and Credential Manager at a fake; returns the fake."""
    from converter_ui import (connection_settings, connections_tab, defect_settings, settings_store,
                              upload_runner)
    patches = {
        (settings_store, "SETTINGS_FILE"): os.path.join(folder, "gui_settings.json"),
        (defect_settings, "SETTINGS_FILE"): os.path.join(folder, "defect_settings.json"),
        (connection_settings, "SETTINGS_FILE"): os.path.join(folder, "connection_settings.json"),
        (connection_settings, "OLD_DEFECT_SETTINGS_FILE"): os.path.join(folder, "defect_settings.json"),
        (upload_runner, "REMEMBERED_FILE"): os.path.join(folder, "upload_settings.json"),
        (connections_tab, "STORE"): store if store is not None else FakeStore(),
    }
    for (module, name), value in patches.items():
        real = getattr(module, name)
        setattr(module, name, value)
        test.addCleanup(setattr, module, name, real)
    without_ado_pat(test)
    return patches[(connections_tab, "STORE")]
