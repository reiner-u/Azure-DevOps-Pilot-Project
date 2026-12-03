"""Where Azure DevOps and ALM are, and how the tool signs in to them: the Connections tab's settings.

Shared by everything that talks to a server (the defect migration and the test case upload), so it is set once, in one
place, and saved with a Save button rather than as a side effect of ticking a box.

NOT SECRETS. The personal access token is never written here: it lives in Windows Credential Manager
(defects.credential_store). The ALM cookie is remembered only as the path of the file holding it. Kept in its own file,
connection_settings.json; on first use it takes over the values the defects tab used to keep in defect_settings.json.

No tkinter in here, so the rules can be tested without a window.
"""
import json
import os
from dataclasses import asdict, dataclass, fields

from defects import ado, alm

from .paths import HERE, ROOT

SETTINGS_FILE = os.path.join(HERE, "connection_settings.json")
OLD_DEFECT_SETTINGS_FILE = os.path.join(HERE, "defect_settings.json")
DEFAULT_COOKIE_FILE = os.path.join(ROOT, "_to_delete", "alm_cookie.txt")


@dataclass
class ConnectionSettings:
    ado_url: str = ""                     # https://dev.azure.com/{organisation}
    ado_project: str = ""
    alm_url: str = ""                     # https://almcsc.saas.microfocus.com (no /qcbin)
    alm_domain: str = ""
    alm_project: str = ""
    cookie_file: str = ""

    def ado_config(self, alm_id_field=""):
        return ado.AdoConfig(base_url=self.ado_url.strip().rstrip("/"), project=self.ado_project.strip(),
                             alm_id_field=(alm_id_field or "").strip())

    def alm_config(self):
        return alm.AlmConfig(base_url=self.alm_url.strip().rstrip("/").removesuffix("/qcbin"),
                             domain=self.alm_domain.strip(), project=self.alm_project.strip())

    def ado_problems(self, token):
        found = []
        if not self.ado_url.strip() or not self.ado_project.strip():
            found.append("Fill in the Azure DevOps organisation URL and project on the Connections tab.")
        if not (token or "").strip():
            found.append("Save a personal access token on the Connections tab.")
        return found

    def alm_problems(self):
        found = []
        if not (self.alm_url.strip() and self.alm_domain.strip() and self.alm_project.strip()):
            found.append("Fill in the ALM server URL, domain and project on the Connections tab.")
        if self.cookie_file.strip():
            if not os.path.isfile(self.cookie_file.strip()):
                found.append(f"No ALM cookie file at {self.cookie_file.strip()}.")
        elif alm.credentials_from_environment() is None:
            found.append("Choose the ALM cookie file on the Connections tab (until an API key is set up, that is how "
                         "the tool signs in to ALM).")
        return found


def defaults():
    """First use: the command line's config files, then whatever the defects tab used to keep, then the cookie file
    where Reiner keeps it."""
    found = ConnectionSettings()
    try:
        config = ado.load_config()
        found.ado_url, found.ado_project = config.base_url, config.project
    except (ado.AdoError, OSError, ValueError, TypeError):
        pass
    try:
        config = alm.load_config()
        found.alm_url, found.alm_domain, found.alm_project = config.base_url, config.domain, config.project
    except (alm.AlmError, OSError, ValueError, TypeError):
        pass
    _lay_over(found, OLD_DEFECT_SETTINGS_FILE)
    if not found.cookie_file and os.path.isfile(DEFAULT_COOKIE_FILE):
        found.cookie_file = DEFAULT_COOKIE_FILE
    return found


def _lay_over(settings, path):
    try:
        with open(path, encoding="utf-8") as fh:
            saved = json.load(fh)
    except (OSError, ValueError):
        return False
    for item in fields(ConnectionSettings):
        if saved.get(item.name):
            setattr(settings, item.name, str(saved[item.name]))
    return True


def load(path=None):
    settings = ConnectionSettings() if os.path.exists(path or SETTINGS_FILE) else defaults()
    _lay_over(settings, path or SETTINGS_FILE)
    return settings


def save(settings, path=None):
    """Write the file. Raises OSError, so the tab can say the save failed instead of pretending it worked."""
    with open(path or SETTINGS_FILE, "w", encoding="utf-8") as fh:
        json.dump(asdict(settings), fh, indent=1)
