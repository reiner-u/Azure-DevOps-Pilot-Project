# Notes for Claude (and anyone new)

Start with `HANDOVER.md` (what the tool is for, how the parts fit, what ADO and ALM taught us), then `README.md` (how to run
it, where code lives, how to change the converter). `CHANGELOG.md` explains why each behaviour exists; check it before
"fixing" something that looks odd.

## Rules for this repository

* It is **public**. Never add the team's test documents, generated workbooks, ALM or ADO data (work item contents, IDs,
  defect text), tokens, cookies, settings files (`local_config.json`, `connection_settings.json`, `*_settings.json`) or
  colleagues' names. Tests use made-up data from `tests/fixtures.py`.
* `.gitignore` is a whitelist (`*` then `!` entries). A new file is untracked until it is listed there. Never `git add -f`.
* Run `run_tests.bat` (or `python -m unittest discover -s tests`) after every change; all tests must pass. Add a test for
  each behaviour you change.
* For converter changes, compare output before and after with `tests/regression_check.py` on real documents (kept outside
  the repository).
* Every command that writes to ADO is a dry run unless given `--create`. Test against ADO with a few cases, never dozens:
  test cases cannot easily be deleted.
* Never log or print a token or cookie value.
* Release = bump `TOOL_VERSION` in `scripts/converter/settings.py`, add a `CHANGELOG.md` entry (what changed and why), build
  with `build_exe.bat`, tag `vYYYY.MM.DD`. Release zips go to users through a work channel, not GitHub.
* Commit messages: `type(scope): lowercase summary` in the past tense, with a body explaining why.

## Layout in one breath

`scripts/converter/` (Excel test documents -> import workbooks, no tkinter), `scripts/uploader/` (import workbooks -> Test
Plans through the API), `scripts/defects/` (ALM -> ADO Bugs; `alm.py` read-only client, `ado.py`, `mapping.py`,
`migrate.py`), `scripts/converter_ui/` (the tkinter window: Test Case Converter, ALM Defect Converter and Connections
tabs, background runners), `tests/`.
