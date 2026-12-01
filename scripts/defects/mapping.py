"""ALM values -> ADO values, and the columns of the Bug CSV.

THIS IS THE FILE TO FILL IN, and it cannot be guessed: the field names and the allowed values come from the process
template of our ADO project. To get them, create one Bug in ADO by hand, export it (Boards > Work Items > the view's
"Export to CSV"), and read the header row and the drop-down values. Then:

  * put the exact CSV column names in BUG_COLUMNS, in the order you want them in the file;
  * fill the three value maps below with every ALM value that appears in the export (the review report lists the ones
    that are still missing, so a first run tells you what to add).

An unmapped value is never invented: it comes out blank and the report says which defects were affected.

Known facts about the native CSV import, from Microsoft Learn (checked Nov 20, 2026; worth confirming against our own
project, because process templates differ):
  * "Work Item Type" and "Title" are required, and an "ID" column must NOT be filled in for new items (a filled ID means
    "update the item with this ID");
  * at most MAX_ROWS_PER_IMPORT items per import;
  * imported items arrive in the type's initial state (New for a Bug), so a closed ALM defect does not import as closed:
    STATE_FROM_ALM is what you would set afterwards (a bulk edit, or the REST API), not something the CSV will honour;
  * identity fields (Assigned To) must match an existing user exactly, as "Display Name <email>";
  * HTML fields (Repro Steps, System Info, Description) keep their markup, so line breaks have to be <p> or <br/>;
  * the imported items are not saved until "Save items" is clicked.
"""
import html as html_text
import re

MAX_ROWS_PER_IMPORT = 1000               # ADO's limit for one CSV import

# The CSV columns, in order. Column 1 must stay "Work Item Type" and column 2 "Title". The rest are the usual Bug fields:
# CHECK EVERY NAME against a Bug exported from our own project before a real import.
BUG_COLUMNS = ("Work Item Type", "Title", "Assigned To", "State", "Area Path", "Severity", "Priority", "Repro Steps",
               "System Info", "Tags")

WORK_ITEM_TYPE = "Bug"

# ALM status -> ADO Bug state. STILL EMPTY, and it is NOT used when a work item is created: proved by test on
# 2026-11-25 that a Bug is always created in its type's initial state, and ADO refuses to save one staged as anything
# else. So this map is for the second pass -- a bulk edit over the migrated bugs, grouped by their ALM-status tag --
# and its values have to come from our own process template. ALM's eleven statuses, and how many defects had each:
#   Closed 25,627 | Rejected 1,037 | Ready For Retest 244 | Assigned 227 | Deferred 200 | New 136 | Fixed 85
#   Need More Info 57 | Re-Opened 22 | Open 4 | In Progress 4
STATE_FROM_ALM = {}

# ALM severity -> ADO severity. Read off the real data: ALM uses exactly four values and they line up one to one.
SEVERITY_FROM_ALM = {"1-Critical": "1 - Critical", "2-High": "2 - High", "3-Medium": "3 - Medium",
                     "4-Low": "4 - Low"}

# ALM priority -> ADO priority. ALM uses three values; ADO's Priority is a number.
PRIORITY_FROM_ALM = {"1-Must Have": "1", "2-Should Have": "2", "3-Want to Have": "3"}

# ALM user name -> "Display Name <email>" of the matching ADO user. Anyone not in here is left unassigned, because an
# identity ADO does not know fails the whole import.
IDENTITIES = {}


def mapped(table, value):
    """A value from a map, or None when the map has no entry for it (blank in the CSV, named in the review notes)."""
    if value is None:
        return None
    return table.get(str(value).strip()) or table.get(str(value).strip().lower())


def tags_for(defect):
    """Tags that keep the ALM provenance on the work item, so an imported Bug can always be traced back.

    Tags are semicolon-separated in the CSV. Keeping the ALM ID and status here means no information is lost even while
    STATE_FROM_ALM is empty and every item imports as New."""
    tags = [f"ALM-{defect.defect_id}" if defect.defect_id else "ALM-no-id", "migrated-from-ALM"]
    if defect.status:
        tags.append(f"ALM-status-{defect.status}")
    return ";".join(tags)


# --- from ALM's REST fields to a Bug -------------------------------------------------------------------------------
# The names on the left are ALM's internal field names (see DEFECT_FIELDS in alm.py), not the headings in an Excel
# export. The names on the right are Azure DevOps reference names, which are what the REST API wants.
BUG_REFERENCE_NAMES = {
    "title": "System.Title",
    "area_path": "System.AreaPath",
    "iteration_path": "System.IterationPath",
    "repro_steps": "Microsoft.VSTS.TCM.ReproSteps",
    "system_info": "Microsoft.VSTS.TCM.SystemInfo",
    "severity": "Microsoft.VSTS.Common.Severity",
    "priority": "Microsoft.VSTS.Common.Priority",
    "found_in": "Microsoft.VSTS.Build.FoundIn",
    "integration_build": "Microsoft.VSTS.Build.IntegrationBuild",
    "tags": "System.Tags",
}

# Everything ALM had that ADO has no field of its own for goes into System Info, so nothing is lost in the move.
# These come first, in this order, with a readable label.
SYSTEM_INFO_LINES = (
    ("ALM defect ID", "id"), ("ALM status", "status"), ("ALM resolution", "user-03"),
    ("Defect type", "user-04"), ("Assigned to in ALM", "owner"), ("Detected by", "detected-by"),
    ("Detected on date", "creation-time"), ("Closing date", "closing-date"), ("Modified date", "last-modified"),
    ("Detected in release", "detected-in-rel"), ("Detected in build", "detection-version"),
    ("Detected in cycle", "detected-in-rcyc"), ("Detected on environment", "environment"),
    ("Target release", "target-rel"), ("Test phase", "user-05"), ("Test environment", "user-06"),
    ("Screen", "user-12"), ("Language", "user-11"), ("Project", "user-01"),
    ("Reproducible", "reproducible"), ("Actual fix time", "actual-fix-time"),
    ("Estimated fix time", "estimated-fix-time"),
    ("Fix details", "user-25"), ("Comments", "dev-comments"),
)

# ALM's own plumbing, which means nothing in Azure DevOps. Everything NOT in here and not used above is carried into
# System Info anyway, under whatever ALM calls it -- so a field nobody has identified yet (ALM's custom fields are
# numbered user-01 to user-25 and several hold real data: Screen, Tested on Browser, Tested in Build) still comes
# across rather than being silently dropped. Losing nothing is the point of a migration.
ALM_INTERNALS = frozenset((
    "ver-stamp", "has-linkage", "has-others-linkage", "has-change", "attachment",
    "request-id", "request-type", "request-note", "request-server", "to-mail",
    "run-reference", "test-reference", "step-reference", "extended-reference", "cycle-reference",
    "cycle-id", "subject", "project",
))

# The fields that get an ADO field of their own, so they are not repeated in System Info.
USED_DIRECTLY = frozenset(("name", "description", "severity", "priority", "closing-version"))

TITLE_LIMIT = 255                    # ADO's System.Title

# ALM writes an embedded screenshot into the HTML as a placeholder its own client swaps out at render time:
#     <img src="file://[IMAGE_BASE_PATH_PLACEHOLDER]RichContentImage_1694634093_1.PNG" />
# Nothing outside ALM can resolve that, so in ADO the picture would be missing from the text while the file itself
# sat in the attachments list. The file name after the placeholder is exactly the attachment name, so once the
# attachment has been uploaded we know the Azure DevOps URL to point at instead.
IMAGE_PLACEHOLDER = "file://[IMAGE_BASE_PATH_PLACEHOLDER]"


def point_images_at_ado(html, image_urls):
    """Rewrite ALM's embedded-image placeholders to the uploaded Azure DevOps attachments."""
    if not html or not image_urls:
        return html
    for name, url in image_urls.items():
        if url:
            html = html.replace(IMAGE_PLACEHOLDER + name, url)
    return html


# ----- ALM's comment thread, as one Azure DevOps comment per ALM comment ---------------------------------------------
# ALM keeps a defect's whole conversation in one HTML field, dev-comments. Each comment opens with a header ALM writes:
#     <b>Mandy Zhang &lt;zhangman&gt;, 6/9/2026:</b>
# and every comment after the first is preceded by a bold line of underscores. The separator and the next header sit
# INSIDE the same <div> as the end of the comment before, so the thread is cut just before each header's <font>, the
# separators are dropped (each ADO comment is its own box), and the <div>s are re-balanced on both sides of each cut.
COMMENT_HEADER = re.compile(r"<b>\s*([^<>]{1,80}?&lt;[\w.\-]+&gt;\s*,\s*\d{1,2}/\d{1,2}/\d{2,4})\s*:", re.I)
_SEPARATOR = re.compile(r"<font[^>]*>\s*<span[^>]*>\s*<b>\s*_{5,}\s*</b>\s*</span>\s*</font>", re.I)
_EMPTY_LINE = r"<font[^>]*>\s*<span[^>]*>\s*<br\s*/?>\s*</span>\s*</font>"
# what can dangle at the end of a cut: blank lines, empty or closing <div>s, and the opening <div> of the NEXT comment
_TRAILING_EMPTIES = re.compile(r"(?:\s|" + _EMPTY_LINE + r"|<div[^>]*>\s*</div>|</div>|<div[^>]*>)+$", re.I)
_DIV_TAG = re.compile(r"<div\b[^>]*>|</div>", re.I)
_EMPTY_DIV = re.compile(r"<div[^>]*>\s*</div>", re.I)
_WRAPPER = re.compile(r"</?(?:html|body)[^>]*>", re.I)


def _balanced(chunk):
    """Open and close <div>s so a piece cut out of the middle of ALM's markup stands on its own.

    Counting is not enough: a piece can open with the </div> of the <div> its header sat in and end with the <div> of
    the next comment, which balances by count and is still broken. So the tags are walked in order."""
    chunk = _TRAILING_EMPTIES.sub("", chunk)
    missing_openers, depth = 0, 0
    for tag in _DIV_TAG.findall(chunk):
        if tag.startswith("</"):
            if depth:
                depth -= 1
            else:
                missing_openers += 1          # closes a <div> that was opened before the cut
        else:
            depth += 1
    chunk = "<div>" * missing_openers + chunk + "</div>" * depth
    return _EMPTY_DIV.sub("", chunk).strip()


def _has_content(chunk):
    text = html_text.unescape(re.sub(r"<[^>]+>", "", chunk)).replace("\xa0", " ").strip()
    return bool(text) or "<img" in chunk.lower()


def split_alm_comments(thread):
    """ALM's comment field -> [one HTML string per comment], oldest first, each still starting with ALM's own
    author-and-date header. A thread with no ALM headers comes back whole, as one comment; an empty one as []."""
    if not thread:
        return []
    thread = _SEPARATOR.sub("", _WRAPPER.sub("", thread))
    cuts = []
    for match in COMMENT_HEADER.finditer(thread):
        start = thread.rfind("<font", cuts[-1] if cuts else 0, match.start())
        cuts.append(start if start != -1 else match.start())
    if not cuts:
        whole = _balanced(thread)
        return [whole] if _has_content(whole) else []
    pieces = [thread[:cuts[0]]] + [thread[a:b] for a, b in zip(cuts, cuts[1:] + [len(thread)])]
    # the piece before the first header is usually an empty spacer <div>; if it holds text, it is kept as a comment
    # of its own (one written before ALM started stamping authors), so nothing is lost
    return [c for c in (_balanced(piece) for piece in pieces) if _has_content(c)]


def comment_header_text(comment):
    """'Mandy Zhang <zhangman>, 6/9/2026' from one split comment, or '' when it has no ALM header."""
    match = COMMENT_HEADER.search(comment)
    return html_text.unescape(match.group(1)).strip() if match else ""


def discussion_comment(alm_id, index, total, comment):
    """The text posted to the Discussion. It goes up as whoever owns the token, dated now -- Azure DevOps cannot post
    as someone else or backdate a comment -- so the first line says where it came from. ALM's own author-and-date
    header follows straight after it, untouched."""
    return f"<p><i>From ALM defect {alm_id}, comment {index} of {total}</i></p>{comment}"


def alm_label(key):
    """A readable name for an ALM field, or the field's own name when nobody has worked out what it is yet."""
    from .alm import DEFECT_FIELDS
    known = DEFECT_FIELDS.get(key)
    return known[0].upper() + known[1:] if known else f"ALM {key}"


def tags_from_alm(defect):
    """Tags that keep the ALM provenance on the Bug, and group it for the state edit that follows a migration."""
    tags = ["migrated-from-ALM"]
    if defect.get("status"):
        tags.append(f"ALM-status-{defect['status']}")
    if defect.get("user-04"):
        tags.append(f"ALM-type-{defect['user-04']}")
    return "; ".join(tags)


def bug_fields_from_alm(defect, area_path, alm_id_field="", title_limit=TITLE_LIMIT, image_urls=None,
                        comments_note=None, iteration_path=""):
    """One ALM defect (as alm.fields_of returns it) -> {ADO reference name: value}, ready for a JSON Patch.

    Nothing is invented: a value with no mapping is left out, and the caller reports it. State is never set, because a
    work item cannot be created in anything but its type's initial state. `comments_note`, when given, replaces the
    comment thread in System Info -- used when the thread is posted to the Discussion instead."""
    names = BUG_REFERENCE_NAMES
    title = (defect.get("name") or f"(no summary in ALM, defect {defect.get('id')})").strip()
    full_title = title if len(title) > title_limit else None
    if full_title:
        title = title[:title_limit - 3].rsplit(" ", 1)[0] + "..."

    defect = dict(defect)
    for key in ("description", "dev-comments", "user-25"):          # the three HTML fields ALM embeds pictures in
        if defect.get(key):
            defect[key] = point_images_at_ado(defect[key], image_urls)

    if comments_note and defect.get("dev-comments"):
        defect["dev-comments"] = comments_note
    lines = [f"{label}: {defect[key]}" for label, key in SYSTEM_INFO_LINES if defect.get(key)]
    named = {key for _label, key in SYSTEM_INFO_LINES} | USED_DIRECTLY | ALM_INTERNALS
    for key in sorted(defect):                     # anything else ALM filled in, so nothing is quietly lost
        if key not in named and defect.get(key):
            lines.append(f"{alm_label(key)}: {defect[key]}")
    if full_title:
        lines.append(f"Full ALM summary: {full_title}")

    fields = {
        names["title"]: title,
        names["area_path"]: area_path,
        names["iteration_path"]: iteration_path,      # blank: left out, and ADO puts the Bug in the project's root
        names["repro_steps"]: defect.get("description") or "",
        names["system_info"]: "<br/>".join(lines),
        names["severity"]: mapped(SEVERITY_FROM_ALM, defect.get("severity")) or "",
        names["priority"]: mapped(PRIORITY_FROM_ALM, defect.get("priority")) or "",
        names["found_in"]: defect.get("detection-version") or "",
        names["integration_build"]: defect.get("closing-version") or "",
        names["tags"]: tags_from_alm(defect),
    }
    if alm_id_field and defect.get("id"):
        fields[alm_id_field] = defect["id"]
    return {name: value for name, value in fields.items() if value not in (None, "")}
