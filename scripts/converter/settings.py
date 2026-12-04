"""Version, default folder names and the organisation-specific settings from scripts/local_config.json.

local_config.json is git-ignored on purpose: the ADO Area Path root and the work item State belong to one organisation and
must not end up in the code repository. scripts/local_config.example.json is the template. Inside the packaged exe the file
is bundled next to the code (build_exe.bat adds it when it exists).
"""
import json
import os
import sys

# Shown in the window's title bar. Bump it for every release (see CHANGELOG.md). build_exe.bat reads this exact line, so keep
# it as TOOL_VERSION = "..." on a line of its own, with no comment after it.
TOOL_VERSION = "2026.12.03.1"

# Folders used by default, next to the scripts' project folder or next to the exe.
SOURCE_DIRNAME = "To Convert"
IMPORTS_DIRNAME = "Converted to ADO"
REPORTS_DIRNAME = "reports"

SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # .../scripts
PROJECT_DIR = os.path.dirname(SCRIPTS_DIR)


def bundled_file(name):
    """Path of a support file (local_config.json, LabelInfo.xml): inside the exe's bundle when packaged, else in scripts/.
    None when it does not exist."""
    for base in (getattr(sys, "_MEIPASS", None), SCRIPTS_DIR):
        if base and os.path.isfile(os.path.join(base, name)):
            return os.path.join(base, name)
    return None


def load_local_config():
    """The settings from local_config.json, or {} when the file is missing or unreadable."""
    path = bundled_file("local_config.json")
    if path is None:
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


LOCAL_CONFIG = load_local_config()
STATE = LOCAL_CONFIG.get("state") or "Design"        # the work item State written on every test case

# Where a test case's pre-conditions go. The ADO Test Case form gained a Pre Condition field in Dec 2026 (the licensing
# team asked for it), so pre-conditions go there and the Steps hold only the Execution steps. False restores the earlier
# layout, in which the pre-condition items were the first steps.
PRECONDITIONS_IN_FIELD = True

# A numbered expected result usually answers the numbered steps one for one ("1. Validate the status 2. Validate the
# dashboard" / "1. Status = Pending 2. Shown under My Pending Tasks"). When both are clean 1..n lists of the same length,
# item 1 goes on step 1, item 2 on step 2 and so on; anything else stays whole on the last step. Needs the Pre Condition
# field, because only then are the steps the execution steps alone. False puts every expected result on the last step.
PAIR_EXPECTED_RESULTS = True

# The display names of the Test Case fields added for this project in Dec 2026. The import matches columns to fields by
# these names, so they must be spelled exactly as the Test Case form shows them.
PRECONDITION_FIELD = "Pre Condition"
# What the Test Case form shows for that field since Dec 2. Only the label changed: ADO cannot rename a field, and the
# import matches field NAMES, so a column headed "Pre Requisite" was auto-mapped to Revised Date. Use the label only in
# text people read in ADO, never as a column header.
PRECONDITION_LABEL = "Pre Requisite"

# Dec 4, 2026 (Vandhana): a requirement can have only one requirement-based suite, so the English and the French test
# cases of a bilingual document go into the same suite and are told apart by a tag. The tag names are hers. Documents
# with one language get no tag. The tags go in a "Tags" column, which the import and the upload both fill.
LANGUAGE_TAGS = {"EN": "English", "FR": "French"}
TAGS_HEADER = "Tags"
AUTOMATED_FIELD = "Automated"                       # Yes / No, defaults to No in ADO
AUTOMATION_COMMENT_FIELD = "Automation Comment"     # free text
