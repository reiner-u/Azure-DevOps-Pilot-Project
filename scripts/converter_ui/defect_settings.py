"""The ALM Defect Converter tab's settings: what it remembers between runs, in defect_settings.json.

Kept apart from gui_settings.json on purpose: the Test Case Converter tab rewrites that file whole every time it saves,
which would wipe these.

NOT SECRETS. The personal access token is never written here: it is saved on the Connections tab, into Windows
Credential Manager. Since Dec 3, 2026 the connection fields (where ADO and ALM are, the cookie file) are set on the
Connections tab too; the tab fills them in here for each run, so the engine and the command line are unchanged.

No tkinter in here, so every rule about what makes a run valid can be tested without a window.
"""
import json
import os
from dataclasses import asdict, dataclass, fields

from converter import area
from defects import ado, alm

from .paths import HERE, ROOT

SETTINGS_FILE = os.path.join(HERE, "defect_settings.json")
LEDGER_FILE = os.path.join(ROOT, "reports", "migrated_defects.jsonl")     # the same ledger the command line uses
DEFAULT_COOKIE_FILE = os.path.join(ROOT, "_to_delete", "alm_cookie.txt")
DEFAULT_ALM_ID_FIELD = "Custom.ALMID"

# The statuses seen in our ALM project (counted Nov 2026). The box takes anything typed, so a status added later still works.
ALM_STATUSES = ("", "New", "Open", "Assigned", "In Progress", "Fixed", "Ready For Retest", "Re-Opened", "Need More Info",
                "Deferred", "Rejected", "Closed")


# Set on the Connections tab and copied in for each run (see with_connection).
CONNECTION_FIELDS = ("ado_url", "ado_project", "alm_url", "alm_domain", "alm_project", "cookie_file")


@dataclass
class DefectSettings:
    # where things are
    ado_url: str = ""                     # https://dev.azure.com/{organisation}
    ado_project: str = ""
    alm_id_field: str = DEFAULT_ALM_ID_FIELD
    alm_url: str = ""                     # https://almcsc.saas.microfocus.com (no /qcbin)
    alm_domain: str = ""
    alm_project: str = ""
    cookie_file: str = ""
    # where the bugs go: the part after the project, as in the Test Case Converter tab
    area_rest: str = ""
    iteration_rest: str = ""
    # which defects
    status: str = ""
    module: str = ""
    defect_ids: str = ""
    query: str = ""
    limit: str = "10"                     # a string, because it is whatever is in the box
    # how
    comments_to_discussion: bool = False
    with_attachments: bool = True

    # ----- what a run uses ------------------------------------------------------------------------------------------
    @property
    def root(self):
        """The first part of every Area and Iteration Path is the ADO project's own name."""
        return area.tidy(self.ado_project) or area.ROOT

    def area_path(self):
        return compose(self.root, self.area_rest)

    def iteration_path(self):
        """Blank means not set, so ADO files the Bug under the project's root iteration."""
        return compose(self.root, self.iteration_rest) if area.tidy(self.iteration_rest) else ""

    def defect_id_list(self):
        return alm.parse_defect_ids(self.defect_ids)

    def alm_query(self):
        return alm.combine_queries(alm.query_for(status=self.status.strip(), user_12=self.module.strip()),
                                   self.query.strip() or None, alm.query_for_ids(self.defect_id_list()))

    def limit_number(self):
        return int(str(self.limit).strip())

    def ado_config(self):
        return ado.AdoConfig(base_url=self.ado_url.strip().rstrip("/"), project=self.ado_project.strip(),
                             alm_id_field=self.alm_id_field.strip())

    def alm_config(self):
        return alm.AlmConfig(base_url=self.alm_url.strip().rstrip("/").removesuffix("/qcbin"),
                             domain=self.alm_domain.strip(), project=self.alm_project.strip())

    # ----- is it runnable? ------------------------------------------------------------------------------------------
    def problems(self, create, token):
        """[what has to be fixed before this run can start], in the order the boxes appear. [] = ready."""
        found = []
        if create:
            if not self.ado_url.strip() or not self.ado_project.strip():
                found.append("Fill in the Azure DevOps organisation URL and project on the Connections tab.")
            if not self.alm_id_field.strip():
                found.append("Fill in the ALM ID field: without it Azure DevOps cannot be asked which defects it "
                             "already has, and a second run would create duplicates.")
            if not (token or "").strip():
                found.append("Save a personal access token (Work Items: read & write) on the Connections tab.")
        if not (self.alm_url.strip() and self.alm_domain.strip() and self.alm_project.strip()):
            found.append("Fill in the ALM server URL, domain and project on the Connections tab.")
        if self.cookie_file.strip():
            if not os.path.isfile(self.cookie_file.strip()):
                found.append(f"No ALM cookie file at {self.cookie_file.strip()}.")
        elif alm.credentials_from_environment() is None:
            found.append("Choose the ALM cookie file on the Connections tab (until an API key is set up, that is how "
                         "the tool signs in).")
        try:
            self.defect_id_list()
        except ValueError as e:
            found.append(f"Defect IDs: {e}.")
        try:
            if self.limit_number() < 1:
                raise ValueError
        except ValueError:
            found.append("How many: a whole number, 1 or more.")
        return found


def with_connection(settings, connection):
    """These settings with the Connections tab's ConnectionSettings filled in."""
    for name in CONNECTION_FIELDS:
        setattr(settings, name, getattr(connection, name))
    return settings


def compose(root, rest):
    """root, or root\\rest. A copy of the root typed at the start of the box is not repeated (as in converter.area)."""
    rest = area.tidy(rest)
    if rest.lower() == root.lower():
        rest = ""
    elif rest.lower().startswith(root.lower() + "\\"):
        rest = rest[len(root) + 1:]
    return root + ("\\" + rest if rest else "")


def defaults():
    """First run: what the command line's config files say, where they exist, so nothing has to be typed twice."""
    found = DefectSettings(area_rest=area.DEFAULT_REST, iteration_rest=area.ITERATION_DEFAULT_REST)
    try:
        config = ado.load_config()
        found.ado_url, found.ado_project = config.base_url, config.project
        found.alm_id_field = config.alm_id_field or DEFAULT_ALM_ID_FIELD
    except (ado.AdoError, OSError, ValueError, TypeError):
        pass
    try:
        config = alm.load_config()
        found.alm_url, found.alm_domain, found.alm_project = config.base_url, config.domain, config.project
    except (alm.AlmError, OSError, ValueError, TypeError):
        pass
    if os.path.isfile(DEFAULT_COOKIE_FILE):
        found.cookie_file = DEFAULT_COOKIE_FILE
    return found


def load(path=None):
    """The remembered settings laid over the defaults. A damaged or missing file gives the defaults."""
    settings = defaults()
    try:
        with open(path or SETTINGS_FILE, encoding="utf-8") as fh:
            saved = json.load(fh)
    except (OSError, ValueError):
        return settings
    for item in fields(DefectSettings):
        if item.name in saved:
            value = saved[item.name]
            setattr(settings, item.name, bool(value) if item.type in (bool, "bool") else str(value))
    return settings


def save(settings, path=None):
    try:
        with open(path or SETTINGS_FILE, "w", encoding="utf-8") as fh:
            json.dump(asdict(settings), fh, indent=1)
    except OSError:
        pass
