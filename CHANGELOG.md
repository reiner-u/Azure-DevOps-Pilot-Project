# Changelog

Newest first. The version is `TOOL_VERSION` in `scripts/converter/settings.py` and shows in the window's title bar.
Release zips are shared through a work channel, not GitHub.

## 2026.12.15.1
- The ALM cookie has to come from the project's defects address, not is-authenticated. Walking the next maintainer through it on his machine, a cookie copied from `.../qcbin/rest/is-authenticated?login-form-required=y` was refused just like the web page's one, while opening `.../qcbin/rest/domains/<domain>/projects/<project>/defects?page-size=1&login-form-required=y` showed a defect and its cookie worked. ALM's own 401 message says the same thing: add the flag to the address you are calling. The address in the messages, the user readme and the handover notes is now that one, and the "wrong cookie" message no longer claims to know it came from the web page.

## 2026.12.15
- Test connection and the defect migration no longer call a live ALM cookie "expired". On Dec 11 a cookie copied from the ALM web page was refused (HTTP 401) while ALM still knew who the user was: that page's session belongs to ALM's web client, which the REST API does not accept. On a 401 the tool now asks ALM whether it still knows the user (`AlmSession.why_refused`) and says either that the cookie has expired or that it came from the web page, with the address to open (`.../qcbin/rest/is-authenticated?login-form-required=y`) and the request to copy it from. The user readme has a new GETTING THE ALM COOKIE section.
- Handover: added `HANDOVER.md` (purpose, architecture, lessons learned about ADO and ALM, open questions) and `CLAUDE.md` (the repository's rules), and started tracking the user readme and `Run Converter.bat`.

## 2026.12.08
- Renamed the tool to ADO Migration Tool (it was ADO Test Converter): it migrates ALM defects as well as test cases now, so "converter" undersold it. The exe is ADO_Migration_Tool.exe, the readme ADO_Migration_Tool_README.txt, the zips ADO_Migration_Tool_v....zip, and the window title says ADO Migration Tool. The Credential Manager entry for the Azure DevOps token is renamed too; a token saved by an older version is moved to the new name the first time it is read, so nobody has to paste theirs again. The settings files keep their names, so saved paths and connections carry over. The Test Case Converter and ALM Defect Converter tabs keep their names.

## 2026.12.04
- English and French test cases are tagged. A requirement can have only one requirement-based suite, so the English and French test cases of a bilingual document go into the same suite, and nothing told them apart (their titles are identical). Each test case on an EN sheet is now tagged "English" and on an FR sheet "French", in a Tags column that the Excel import and Upload to ADO both fill; the upload keeps its own tc-upload tag alongside and checks the language tag on read-back. The tag names are Vandhana's. Import or upload the English sheet first, then the French one, into the same suite. Documents with one language get no tag and come out exactly as before; the Manual/Automated split is unchanged and keeps the language. Checked on 37 documents: apart from the new column and the Read Me, every cell is as before.

## 2026.12.03.1
- Uploaded test cases no longer each need a tag of their own. The key the upload recognises a test case by (a fingerprint of its document, sheet, scenario ID and title) goes in a Test Case field called "Upload Key" when the project has one, and only the shared "tc-upload" tag is added. One unique tag per test case would have filled the project's tag list, which everyone sees. Until the field exists the tool carries on as in 2026.12.03 and says so after each check; test cases tagged that way are still recognised once the field is added, so nothing is uploaded twice during the switch.

## 2026.12.03
- Upload to ADO. A new button beside Convert sends a reviewed workbook from Converted to ADO straight into a test suite through the Azure DevOps API, instead of the Excel import in Test Plans. Choose the workbook, the sheet (or every sheet, each into a new suite named after it), the plan and the suite from Azure DevOps's own lists; Check runs everything but sends nothing, Upload creates. Before anything is created it checks that every column is a Test Case field (the Excel import had quietly mapped a "Pre Requisite" column to Revised Date), that the Area and Iteration Paths exist and that the suite is in the plan. Pictures named in a Description are attached, an expected-result picture to its step. Each test case is tagged, so an upload run twice creates nothing new, and each one is read back and compared with its row. Proved on 63 real test cases from two workbooks: all 63 read back identical, and a second run created none. Also on the command line: scripts/upload_test_cases.py, a dry run unless --create.
- A Connections tab holds the Azure DevOps and ALM details and the personal access token in one place, for both the upload and the defect migration, with Save, Discard changes and Remove saved token and a line that says what is saved. Test connection checks, without changing anything, that the token works and whether it can use Work Items and Test Management, and that the ALM cookie still works. The defects tab no longer has its own copies of these boxes or the Remember tick box.
- The upload button is greyed out until a token is saved; the token needs Work Items and Test Management (Read & write).
- Automation Comment is written as HTML like Description and Pre Condition (its type was read from Azure DevOps). No document in use changes.

## 2026.12.02.2
- The column is headed "Pre Condition" again. Vandhana's change to "Pre Requisite" turned out to be the label on the Test Case form only: ADO cannot rename a field, and the import matches field names, so 2026.12.02.1's "Pre Requisite" column had nothing to map to and was auto-mapped to Revised Date (Pre Requisite stayed empty). The form still shows the field as Pre Requisite, and the Read Me now says to map the column to Pre Condition. 2026.12.02.1 was not handed out.
- Numbered expected results that answer numbered steps one for one go on their own steps. When the Execution text is a clean 1, 2, 3... list and the Expected Result is a clean list of exactly as many items, result 1 goes on step 1, result 2 on step 2 and so on; anything else stays whole on the last step as before. In the documents in use this changes 34 test cases (23 of them in the AIV State and Action document) and nothing else: every one holds exactly the old text, split by its own numbers. Four of the 34 are wrong: on the WithNOA Manual sheet of "LTC E2E Scenarios _ Application" the seven numbered results are outcomes of the whole scenario that happen to match seven steps. The review notes name every paired case for that reason; move such results back to the last step before importing, or convert that document from the command line with --results-on-last-step.

## 2026.12.02.1
- The Pre Condition field is now called Pre Requisite in ADO (renamed by Vandhana on Dec 2), and the import matches columns to fields by name, so the column is now headed "Pre Requisite". A workbook made by 2026.12.02 or earlier still has a "Pre Condition" column: either convert it again, or pick Pre Requisite for that column in the import's mapping screen. Same field, same content, nothing else changed.

## 2026.12.02
- Test cases fill the project's new fields. ADO's Test Case form gained Pre Condition, Automated (Yes/No) and Automation Comment. The source pre-conditions now go into Pre Condition instead of becoming the first steps, so the Steps are the source's Execution steps only. Automated is Yes when the source's Automated column says so and No otherwise (ADO's default), and the source's Automation Notes go into Automation Comment. ADO's built-in Automation status is left at Not Automated: only ADO can set it, when a test case is linked to an automated test. A case with pre-conditions but no execution steps gets one step saying so, to carry its expected result, and the report names those cases. All three columns map by name on import, checked with a test import on Dec 2.
- An ADO Iteration Path box sits under the Area Path. It starts at the 26-27 academic year, since the old pilot test plan no longer exists, and an Iteration Path column is written only when the box is filled in.
- Line breaks survive the import. Description and Pre Condition are HTML fields in ADO, and the Dec 2 test import showed that plain line breaks are dropped there, so every multi-line Description imported so far ran its lines together. Those two cells are now written with <br/> between lines, and with &, < and > escaped so that a placeholder such as "< randomized question >" is not read as a tag and lost. In Excel you will see the tags; ADO shows separate lines. Checked on every document in use: once the HTML is undone, every cell is the same text as before.
- The ALM Defect Converter tab works. It holds the ALM and ADO connection details, the defect filter, the Area and Iteration Path and the run options, and runs a dry run before anything is created. Settings are remembered next to the exe (no secrets in that file). The ADO personal access token can be kept in Windows Credential Manager when "Remember" is ticked, because ADO shows a token only once; ADO_PAT still overrides it. ALM sign-in comes from a cookie file or environment variables, never from a file in this folder.
- Migrated defects can bring their ALM comment thread into the Bug's Discussion, with inline images, instead of only into System Info.
- A missing or malformed ALM cookie file is explained instead of crashing the migration.
- The window stays within a laptop screen's width again; the token note had pushed it to 1093 pixels.
- The build fails properly when the zip cannot be made, instead of reporting success with no zip.

## 2026.11.30.1
- Sanity-check documents convert. A column headed "Scenario#" is now read as the test case ID and one headed "Test Steps" as the Execution steps, which is what the ERRISA sanity workbook calls them; it was being refused outright and now gives 30 test cases (7 manual, 23 automated). "Step Action" and "Step Expected" are deliberately NOT read as steps: those are the columns this tool writes, not ones a source document uses.
- Evidence of a past run stays out of the Description. A sanity tracker keeps one Pass/Fail, Tester, Date and Defect column per build, and thirteen rounds of them were being copied into every test case's Description (660 characters of who ran what in 2021 on one case). Those columns are now listed in the report instead, like the review stamps already were. Test-data columns are kept, because they name the resident or application a case runs against. The only other documents affected are the two LTC end-to-end ones, which lose a "Tester(optional)" and a "Pass/Fail" line from their Descriptions; nothing else about any document changed, checked cell by cell.
- A document that is not a test document is now named as one. Instead of "no test sheet recognised", which reads like a fault in the tool, the report says what the document looks like: a decision table, a data-entry template, a table of data records, or one scenario written as prose (a test charter). Four of the workbooks in use are one of those, and each used to come back as an error people re-reported. This only ever applies to a document that was already refused, so it cannot change a conversion.
- The report flags a test-data cell that looks like a sign-in. One sanity document carries addresses and passwords in its test-data column, and a Description is readable by everyone with access to the ADO project. Nothing is removed; the note says to check with the team before importing.
- The exe carries its company, product, description and version. An unsigned exe with none of those is the shape antivirus heuristics distrust, and one tester's managed machine quarantined the 2026.11.30 build as "Severe". This is not a fix on its own, only a signing certificate is, but it costs nothing. `build_exe.bat onedir` also builds a folder version, which does not unpack itself into %TEMP% at launch; try that on a machine that quarantines the one-file exe.

## 2026.11.30
- Documents whose columns are headed "Scenario Expected Result" and "Scenario Pre-condition" now convert. They were being refused with "no test sheet recognised": the description column was allowed a "Test Scenario" prefix and these two were not, so plain "Expected Result" worked and theirs did not. Reported by the licensing team, whose two LTC end-to-end documents now give 76 test cases each across three sheets.
- A column about when something happened is no longer read as the thing itself. "Execution Date" was being treated as the Execution steps. It happened to do no harm in the documents seen so far, because the real Execution column sat to its left and the first match wins, but a document with the date column first would have been converted from the wrong column without any warning.
- No other change to how documents are converted.

## 2026.11.24
- The window fits the screen it opens on. It used to ask for 800 pixels of height with a natural height of 830, which is taller than a laptop screen at 150% scaling (about 1365x853 as the tool sees it), so the bottom row of Open buttons was never drawn at all: the only way to find it was to drag the window onto a bigger monitor and stretch it. Reported by Reiner on his laptop.
- The footer is now laid out before the panes that stretch, so it cannot be pushed off the bottom whatever the window size, and the window caps itself to the screen height when it opens.
- The document list, the results table and the details box start smaller (6 rows, 6 rows and 5 lines), which brings the natural height down from 830 to 702 pixels. They still stretch to fill a large monitor exactly as before, and the smallest allowed window is now 760x520 instead of 820x640.
- Closing the window no longer leaves a 100 ms timer running, which used to make Tk log an error about a callback on a window that was already gone.
- No change to how documents are converted.

## 2026.11.20.2
- The window now has two tabs. "Test Case Converter" is everything that was there before, unchanged. "ALM Defect Converter" is a placeholder that says "Work in Progress": the converter for turning ALM defect exports into Azure DevOps Bug work items will live there once it is built.
- No change to how test documents are converted.

## 2026.11.20.1
- Documents with an "Automated (Yes or No)" column now give a Manual and an Automated import sheet instead of one mixed sheet, the same way English and French expected results give an EN and an FR sheet. A document with both gives four sheets (EN Manual, EN Automated, FR Manual, FR Automated). A sheet where every case is on the same side is not split.
- The column is filled in by hand, so only a value whose first word means yes counts as automated ("Yes, partially" does); a value whose first word means no counts as manual; blanks and strays ("N/A", "TBD", "duplicate", "45/53") count as unmarked. Unmarked cases go on the Manual sheet and every one of them is named in a review note. A document where every case says No gets no note, because nothing had to be decided.
- The window has two buttons instead of three: "Check Conversion Compatibility" (the old dry run) and "Convert selected", which now always writes the next version (V2, V3...) without asking first. Earlier versions are still never overwritten.
- Checked against every document to hand: the 22 older documents, the current working copies and the new Contact document give exactly the same test cases as 2026.11.20, cell for cell, only spread over the new sheets. The Read Me sheet gains a "Manual / automated" line and now lists the real sheet names.

## 2026.11.20
- Restructured for readability and modularity. No change to what the converter produces: all 22 older documents, the 7 current working copies and several deliberately broken files give identical import workbooks (every cell, row height, picture and sensitivity label), identical review notes and identical reports before and after.
- The single 1,000-line converter script is now a package, `scripts/converter/`, with one job per file (headers, steps, cases, planning, checks, writer, label, images, convert, batch, cli). The window is `scripts/converter_ui/`. `build_import_from_source.py` and `converter_gui.py` stay as the entry points, so the batch files and commands are unchanged.
- A test case is now a `Case` record with named fields instead of a dictionary with keys added along the way, a report line is a `ReportRow`, and a header row is a `Header`.
- Column header wordings are a table (`HEADER_PATTERNS`) with examples; review notes are a list of small checks (`CHECKS`), so adding either is a one-line change.
- The Area Path is passed to the conversion instead of being kept in a global that the window changed.
- Tests: about a hundred checks on made-up documents (`run_tests.bat`), a regression tool for comparing output on your own documents (`tests/regression_check.py`), and `build_exe.bat` runs the tests before building.
- Only wording change: the "Area Path is still the placeholder" note now names the right config keys (`area_root` and `area_rest`).

## 2026.11.19
- Folders renamed for clarity: `source` is now `To Convert` and `imports` is now `Converted to ADO` (the `reports` folder is unchanged). The window labels say the same. Settings remembered from an older version still work; a remembered folder that no longer exists falls back to the new default.
- The exe is now built straight into the project folder instead of a `share` subfolder, so the latest build is in the main directory. Release zips go in `releases/`, and the end-user guide is `ADO_Test_Converter_README.txt` next to the exe.

## 2026.11.05.1
- Step numbers glued to the text (`1.User clicks...`, `2)Select...`) are now read as numbering. Before, the number stayed in the step text, and a glued number in the middle of a cell left two steps merged into one. Only a list that runs 1, 2, 3... from the start of the cell counts, so `1.5 mm`, `1.1 Check` and version numbers are left alone.

## 2026.11.05
- The ADO Area Path is set per run. The window has an "ADO Area Path" row: a fixed, locked root followed by a box for the rest (remembered between runs; blank means the root only). `--area` does the same on the command line.
- The root and the box's default come from `scripts/local_config.json` (`area_root`, `area_rest`; an older `area_path` still works). The root is kept in that git-ignored file on purpose, not in the code.
- The report has an `area_path` column showing which path each file was built with.

## 2026.10.27.1
- Misspelled column headers are now read as what they obviously mean ("Pre-conditon", "Excution"). Before this, a document with a misspelled Execution header was skipped as "no test sheet recognised", and a misspelled Pre-condition header was copied into the Description instead of becoming steps. Each corrected header is listed in the report notes so it can be checked.

## 2026.10.27
- The ADO Area Path now comes from `scripts/local_config.json` (not committed; copy `local_config.example.json`). Without it the placeholder is used and every report says so.
- Clearer message when a document has no recognisable test sheet: it lists the sheets looked at and tells people what to send to whoever maintains the tool.
- `build_exe.bat` bundles the local config and sensitivity label only if they exist, and writes a versioned zip.

## 2026.10.26
- First shareable build: window (`converter_gui.py`) packaged as a single exe.
- Test sheets and columns are found from the header row instead of sheet names, so other OSAP modules convert too.
- Multi-sheet documents, bilingual one-row documents (EN Import and FR Import sheets), long titles shortened with the full text kept in the Description, pictures carried over as attachments.

## 2026.10.21
- First converter for the Financial Literacy documents.
