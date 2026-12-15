"""Test connection: what the token and the ALM cookie can actually do, as a list of plain-language lines.

Read-only calls only. What a token may *write* cannot be learned without writing something, so the last line says so
rather than claiming more than was checked.

Each line is (ok, text): True passed, False failed, None just information.
"""
import urllib.parse

from defects import ado, alm
from uploader.testplans import TestPlans

WRITE_NOTE = ("Whether the token may also create (Read & write) cannot be checked without creating something; the first "
              "dry run and upload will show it.")


def check_ado(settings, token, session_factory=None):
    lines = []
    if not settings.ado_url.strip() or not settings.ado_project.strip():
        return [(False, "Azure DevOps: fill in the organisation URL and the project.")]
    if not (token or "").strip():
        return [(False, "Azure DevOps: no token. Paste one in and Save.")]
    session = (session_factory or _ado_session)(settings, token)
    api = TestPlans(session)
    try:
        lines.append((True, f"Azure DevOps: the token works, signed in as {api.signed_in_as()}."))
    except ado.AdoError as e:
        refused = "HTTP 401" in str(e) or "HTTP 403" in str(e)
        return [(False, "Azure DevOps: the token was refused. It may have expired, been revoked or been mistyped."
                 if refused else f"Azure DevOps: could not connect. {str(e)[:200]}")]
    try:
        session.request("GET", session._url(f"/_apis/projects/{urllib.parse.quote(settings.ado_project.strip())}"))
        lines.append((True, f"Project {settings.ado_project.strip()!r} found."))
    except ado.AdoError:
        lines.append((False, f"Project {settings.ado_project.strip()!r} not found, or this token cannot see it."))
        return lines
    try:
        api.field_names()
        lines.append((True, "Work Items: can read (needed for the defect migration and the upload)."))
    except ado.AdoError:
        lines.append((False, "Work Items: refused. Give the token Work Items (Read & write)."))
    try:
        plans = api.plans()
        lines.append((True, f"Test Management: can read ({len(plans)} test plans). The Upload to ADO button can be used."))
    except ado.AdoError:
        lines.append((False, "Test Management: refused. Give the token Test Management (Read & write) to upload test "
                             "cases."))
    lines.append((None, WRITE_NOTE))
    return lines


def check_alm(settings, session_factory=None):
    if not (settings.alm_url.strip() and settings.alm_domain.strip() and settings.alm_project.strip()):
        return [(None, "ALM: not set up (only the defect migration needs it).")]
    if not settings.cookie_file.strip():
        return [(None, "ALM: no cookie file chosen (only the defect migration needs it).")]
    session = None
    try:
        session = (session_factory or _alm_session)(settings)
        count = session.defect_count()
        return [(True, f"ALM: the cookie works ({count:,} defects visible in {settings.alm_project.strip()}). It lasts "
                       f"about an hour.")]
    except alm.CookieFileError as e:
        return [(False, f"ALM: {str(e).splitlines()[0]}")]
    except alm.AlmError as e:
        if "401" not in str(e):
            return [(False, f"ALM: {str(e)[:200]}")]
        if session is not None and getattr(session, "borrowed_session", False):
            return [(False, "ALM: " + session.why_refused())]          # expired, or the wrong kind of cookie
        return [(False, "ALM: the cookie has expired. Copy a fresh one into the file (it lasts about an hour).")]


def _ado_session(settings, token):
    return ado.AdoSession(settings.ado_config(), token=token.strip(), dry_run=True)


def _alm_session(settings):
    config = settings.alm_config()
    return alm.AlmSession(config).use_cookie_header(alm.read_cookie_file(settings.cookie_file.strip()))
