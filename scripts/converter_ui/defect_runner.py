"""Runs a defect migration (a dry run, or for real) on a background thread, and the texts the tab shows about it.

Messages, in the order they arrive:
    ("found", n, warnings)          the ALM query answered; warnings are path problems found on a dry run
    ("defect", i, n, result)        one defect finished (a migrate.Migrated)
    ("done", results, summary, create)
    ("stopped", text)               something the person can fix: an expired cookie, a wrong path, a refused token
    ("error", traceback_text)       something unexpected

The engine is the command line's (defects.migrate), so the window and migrate_defects.py cannot drift apart.
"""
import os
import queue
import re
import threading
import traceback

from defects import ado, alm, migrate as migration
from defects.ledger import Ledger

from . import defect_settings


def alm_session(settings):
    """Sign in to ALM: with the saved cookie when there is one, else with credentials from the environment."""
    config = settings.alm_config()
    if settings.cookie_file.strip():
        return alm.AlmSession(config).use_cookie_header(alm.read_cookie_file(settings.cookie_file.strip()))
    return alm.connect(config)


def ado_session(settings, token, create):
    return ado.AdoSession(settings.ado_config(), token=(token or "").strip() or None, dry_run=not create)


class DefectRunner:
    def __init__(self):
        self.messages = queue.Queue()

    def start(self, settings, token, create, alm_factory=alm_session, ado_factory=ado_session,
              ledger_file=defect_settings.LEDGER_FILE):
        args = (settings, token, create, alm_factory, ado_factory, ledger_file)
        threading.Thread(target=self._work, args=args, daemon=True).start()

    def pending(self):
        """Yield every message that has arrived and not been handled yet."""
        try:
            while True:
                yield self.messages.get_nowait()
        except queue.Empty:
            return

    def _work(self, settings, token, create, alm_factory, ado_factory, ledger_file):
        put = self.messages.put
        opened = []                     # the ALM session, once there is one, to ask why it was refused
        try:
            area, iteration = settings.area_path(), settings.iteration_path()
            target = ado_factory(settings, token, create)
            warnings = []
            if target.token:                       # read-only GETs, so a dry run with a token checks them as well
                warnings = target.check_paths(area, iteration)
                if warnings and create:
                    put(("stopped", "\n\n".join(warnings) + "\n\nNothing was created."))
                    return
            with alm_factory(settings) as source:
                opened.append(source)
                defects = list(source.defects(query=settings.alm_query(), limit=settings.limit_number()))
                put(("found", len(defects), warnings))
                if not defects:
                    put(("done", [], migration.summarise([]), create))
                    return
                already = migration.already_in_ado(target, defects)
                os.makedirs(os.path.dirname(ledger_file), exist_ok=True)
                results = migration.migrate(
                    defects, source, target, area, Ledger(ledger_file),
                    progress=lambda i, n, result: put(("defect", i, n, result)),
                    with_attachments=settings.with_attachments, already=already,
                    comments_to_discussion=settings.comments_to_discussion, iteration_path=iteration)
            put(("done", results, migration.summarise(results), create))
        except (alm.CookieFileError, alm.AlmError, ado.AdoError) as e:
            put(("stopped", explain(e, opened[0] if opened else None)))
        except Exception:
            put(("error", traceback.format_exc()))


def explain(error, alm_session=None):
    """What to tell the person, with the most common fix spelled out.

    An ALM 401 has two usual causes with the same answer: an expired cookie, or one copied from the ALM web page,
    which the REST API does not accept. With the session at hand, ALM is asked which (AlmSession.why_refused)."""
    text = str(error)
    if "401" in text and isinstance(error, alm.AlmError):
        if alm_session is not None and getattr(alm_session, "borrowed_session", False):
            try:
                return text + "\n\n" + alm_session.why_refused()
            except Exception:
                pass
        return (text + "\n\nThe ALM cookie has most likely expired (they last about an hour). Sign in to ALM in the "
                "browser, copy the Cookie header again into the cookie file, and run again.")
    if "401" in text and isinstance(error, ado.AdoError):
        return text + "\n\nAzure DevOps refused the personal access token: check it has not expired, and has Work Items (read & write)."
    return text


# ----- texts -----------------------------------------------------------------------------------------------------------
def human_bytes(count):
    for unit in ("bytes", "KB", "MB", "GB"):
        if count < 1024 or unit == "GB":
            return f"{count:,.1f} {unit}" if unit != "bytes" else f"{count:,} bytes"
        count /= 1024


def outcome(result):
    """The Result column for one defect."""
    if result.failed:
        return "FAILED"
    if result.skipped:
        return "skipped"
    if result.work_item_id:
        return "created" + (" (comments incomplete)" if result.comment_error else "")
    return "would be created"


def _readable(value, limit=300):
    text = re.sub(r"<br\s*/?>", "\n      ", str(value), flags=re.I)
    text = re.sub(r"<[^>]+>", "", text).replace("&nbsp;", " ").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    text = re.sub(r"[ \t]+", " ", text).strip()
    return text if len(text) <= limit else text[:limit] + " ..."


def defect_details(result):
    """The Details box for one defect: what happened, then exactly what was (or would be) written to the Bug."""
    lines = [f"ALM defect {result.alm_id}: {outcome(result)}"
             + (f" -> work item {result.work_item_id}" if result.work_item_id else "")]
    if result.skipped:
        lines.append(f"Why: {result.skipped}")
    if result.failed:
        lines.append(f"Error: {result.failed}")
    if result.comment_error:
        lines.append(f"WARNING: {result.comment_error}")
    if result.attachment_names:
        lines.append(f"Attachments: {result.files} ({human_bytes(result.bytes)}): {', '.join(result.attachment_names)}")
    if result.comment_headers:
        lines.append(f"Comments to the Discussion: {len(result.comment_headers)}")
        lines += [f"   {i}. {header}" for i, header in enumerate(result.comment_headers, 1)]
    if result.fields:
        lines.append("")
        lines.append("Fields on the Bug:")
        lines += [f"   {name}: {_readable(value)}" for name, value in sorted(result.fields.items())]
        lines.append("   State: not set (a work item is always created in its initial state)")
    if result.unmapped:
        lines.append(f"ALM values with no ADO equivalent (left blank): {', '.join(result.unmapped)}")
    return "\n".join(lines)


def run_summary(summary, create):
    """The status line after a run."""
    head = (f"Created {summary['created']}" if create else f"Dry run: {summary['defects']} found, nothing sent")
    parts = [head]
    if not create:
        parts.append(f"{summary['defects'] - summary['skipped'] - summary['failed']} would be created")
    parts.append(f"{summary['skipped']} skipped")
    parts.append(f"{summary['failed']} failed")
    if summary.get("comments"):
        parts.append(f"{summary['comments']} comment(s)")
    parts.append(f"{summary['files']} attachment(s), {human_bytes(summary['bytes'])}")
    if summary.get("comment_errors"):
        parts.append(f"{summary['comment_errors']} with comments missing")
    return ", ".join(parts) + "."
