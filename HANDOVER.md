# Handover: ADO Migration Tool

Written in December 2026, when the tool passed from its first author to the next co-op. Read this first, then `README.md`
(how to run it and where the code is) and `CHANGELOG.md` (why each change was made, newest first). The docstrings at the
top of each package (`scripts/converter/__init__.py`, `scripts/defects/__init__.py`, `scripts/uploader/__init__.py`) map
their modules in the order the work flows.

## What the tool is for

The QA team is piloting a move from test documents in Excel/SharePoint and defects in ALM (OpenText/Micro Focus ALM,
formerly HP Quality Center) to Azure DevOps (ADO). The tool does three jobs, one tab each:

| Tab | What it does | Needs |
|---|---|---|
| Test Case Converter | Reads the team's Excel test documents and writes ADO Test Plans import workbooks (one test case per source row). With a token, **Upload to ADO...** sends a reviewed workbook straight into a test suite through the API. | Nothing to convert (works offline). A token for the upload. |
| ALM Defect Converter | Reads defects from ALM's REST API and creates them in ADO as Bug work items, with attachments and comments. Always dry run first. | An ADO token and an ALM cookie (see below). |
| Connections | The ADO organisation/project and token, the ALM server/domain/project and cookie file. Save / Discard, Test connection. | |

Users get a zip (exe + `ADO_Migration_Tool_README.txt`) through a work channel, **never through GitHub**. Two
Word how-tos (test case conversion; Connections and ALM tabs) live with the team, not in this repository.

## How it fits together

```
Excel test document --(converter)--> import workbook --(ADO's Excel import, by hand)--> Test Plans
                                            \--(uploader, Upload to ADO...)----------> Test Plans (API)
ALM REST API --(defects: alm.py -> mapping.py -> migrate.py -> ado.py)--> ADO Bugs (API)
```

* `scripts/converter/` knows nothing about ADO's API or tkinter. `cases.py` turns a row into a `Case`; `writer.py` writes the
  import sheet; `checks.py` adds review notes; `planning.py` decides which sheets (EN/FR, Manual/Automated).
* `scripts/uploader/` reads an import sheet back (`workbook.py`), builds the Steps XML (`steps_xml.py`), and talks to Test
  Plans (`testplans.py`). `upload.py` checks everything before creating anything, then reads each case back and compares.
* `scripts/defects/` is two routes. The **live route** (used by the tab and `migrate_defects.py`): `alm.py` (read-only ALM
  client), `mapping.py` (`bug_fields_from_alm`, `tags_from_alm`), `migrate.py`, `ado.py`, `ledger.py`. The **older CSV
  route** (`build_bugs_from_defects.py`: `headers`, `defect`, `writer`, `convert`, `batch`, `cli`) writes Bug CSVs from an
  ALM Excel export; it still works but the live route replaced it.
* `scripts/converter_ui/` is the window. The tabs are thin: the work runs on a background thread (`*_runner.py`) that posts
  messages the tab polls every 100 ms. The engines never import tkinter, so everything is testable without a screen.
* Every command-line entry point (`build_import_from_source.py`, `upload_test_cases.py`, `migrate_defects.py`,
  `alm_check.py`) is a dry run unless given `--create`.

## Things learned the hard way (do not relearn them)

**ADO Test Plans Excel import**
* Columns are matched to fields by **field name, not form label**. A field relabelled on the form keeps its old name; a
  column headed with the label is mapped to the wrong field or dropped (once, silently, to Revised Date). Hover a field on
  the form to see its real name. The converter writes the Pre-condition as `Pre Condition` for this reason.
* HTML fields (Description, Pre Condition, Automation Comment) need `<br/>` for line breaks; plain newlines collapse. Step
  Expected keeps its line breaks through the import.
* Two-row layout per case: a title row (Work Item Type, Title, Area Path, State, ...) then one row per step with Test
  Step, Step Action and Step Expected **on the same row**. A filled ID means "update that case", so new cases leave it blank.
* Titles are at most 128 characters (the converter shortens and keeps the full text in Description).
* Area and Iteration paths must already exist, spelled exactly as ADO shows them (spaces and dashes included).
* Importing never deduplicates: importing the same sheet twice makes two copies.

**ADO API**
* Steps XML: `<steps id="0" last="N+1">`, step ids start at 2; `parameterizedString` holds HTML, XML-escaped. A picture
  on a step is an `AttachedFile` relation with the comment `[TestStep=<id>]:`.
* An API-created test case is assigned to its creator; PATCH `System.AssignedTo` to empty clears it.
* The organisation-level `testplan/suites?testCaseId=` lookup returned nothing on this server; walk a plan's suites instead.
* A work item is always created in its type's **initial state** (New for a Bug); ADO refuses any other. The ALM status is
  kept in an `ALM-status-...` tag so a second pass can set states later (not built; see open questions).
* Deleting a suite, or Remove on a test case, does **not** delete test cases. Deleting needs the "Delete and restore work
  items" permission, which a tester usually lacks, so a bad upload may not be undoable by the person who made it. Test with
  a handful of cases, never dozens.
* A requirement can have only one requirement-based suite, so English and French cases of one document share it and are
  told apart by an `English` / `French` tag.
* Duplicate guard for uploads: a key (hash of document without version + sheet + scenario ID + title) kept in the
  `Upload Key` field (`Custom.UploadKey`) when the project has it, else in a tag. Defects are recognised by their ALM ID
  field (`Custom.ALMID`) and a local ledger (`reports/migrated_defects.jsonl`).

**Tokens and ALM sign-in**
* The ADO personal access token needs Work Items (Read & write), plus Test Management (Read & write) to upload test cases.
  It is kept in Windows Credential Manager (`credential_store.py`), never in a file; an `ADO_PAT` environment variable
  overrides it. Tokens are personal: each user makes their own.
* Until an ALM API key is issued, the tool borrows a signed-in browser session (the "cookie"), which lasts about an hour.
  Open the project's own REST address with the login flag,
  `.../qcbin/rest/domains/<domain>/projects/<project>/defects?page-size=1&login-form-required=y`, and copy the Cookie
  request header **of that request**. Proven the hard way: a cookie from the normal ALM web page, and one from
  `.../qcbin/rest/is-authenticated?login-form-required=y`, were both refused by the defects call (HTTP 401) while ALM
  still knew who the user was. `AlmSession.why_refused()` tells "expired" apart from "wrong cookie" and prints the
  address. If that address itself shows an authentication error in the browser, the account lacks access to the project.
* The tool never logs a borrowed session out (that would sign the user out of their browser).

**Windows and the exe**
* The exe is unsigned. Defender/AppLocker may quarantine the one-file build; the folder build (`build_exe.bat onedir`)
  and `Run Converter.bat` (runs from the Python source, no exe) are the fallbacks.
* Laptops at 150% scaling report about 1365x853; the window is sized to fit (`App._size_that_fits`), and tests pin it.

## Working on it

* `run_tests.bat` (about 400 tests, under a minute). `build_exe.bat` runs them first and stops if one fails. The window
  tests run hidden when tkinter and a screen exist.
* Before and after changing the converter, run `tests/regression_check.py` on real documents (see README). "differences:
  0" is the goal unless the change was meant to alter output.
* Release: bump `TOOL_VERSION` in `scripts/converter/settings.py` (date-based, e.g. `2026.12.15`), add a `CHANGELOG.md`
  entry saying what changed and why, run `build_exe.bat` and `build_exe.bat onedir`, tag `vYYYY.MM.DD`, push. Zips go to
  users through a work channel.
* `.gitignore` is a whitelist: nothing is tracked unless listed. Check `git status` before every commit.

## Never put in the repository

This repository is public. Keep out: the team's test documents and anything generated from them, ALM/ADO data (defects,
work item contents, IDs), tokens and cookies, `local_config.json` / `connection_settings.json` and other settings files,
colleagues' names, and the internal how-tos. Tests use made-up documents only (`tests/fixtures.py`).

## Open questions at handover

Decisions for the team, not bugs:
1. **ALM status -> Bug state.** Agree the mapping (and reasons), then build the second pass that moves migrated Bugs out of
   New, grouped by their `ALM-status-...` tag. Whether original dates matter (backdating needs an admin's bypass rules).
2. **Scope and timing of the full defect migration.** One ALM project holds about 27,650 defects, 96% with attachments; at
   about 2 seconds a defect a full run is many hours, so it needs the **ALM API key** (a cookie lasts an hour).
3. **Who may upload and delete.** Upload needs permission to create work items in the target area; undoing a mistake needs
   delete rights.
4. **Documents that are not step-based** (decision tables, batch evidence, flow notes) cannot become test cases and need
   another home.
5. **Business requirements:** whether they move into ADO, in what form, and whether test cases are bulk-linked to them.
6. **Ownership and distribution** of the tool after the pilot (where zips live, who builds them, code signing).

Ideas discussed but not built: a dedicated tab with the test plan / suite tree and Area/Iteration pickers read live from
ADO (the Upload window already lists plans and suites; the pickers would replace typed paths); uploading chosen rows only;
re-downloading attachments after a defect run to prove they match.
