ADO MIGRATION TOOL  (OSAP test documents and ALM defects -> Azure DevOps)
Version 2026.12.15.1

WHAT IT DOES
Reads OSAP test case Excel documents (the ones kept on SharePoint) and builds an Excel import
workbook for Azure DevOps Test Plans: one test case per row of the original, with the
pre-conditions in the test case's Pre Condition field (shown as Pre Requisite on the form), the
execution split into separate steps, and the expected result on the last step. Your original files
are never changed. Text is copied as written (typos included); the only
exception is a description longer than 128 characters, which ADO cannot take as a title: the title
is shortened and the full text is kept in the test case Description.

HOW TO USE IT
1. Put the folder you were given somewhere you can write to (for example your Documents folder).
   Do not run it from inside the zip file.
2. Copy the Excel test documents you want to convert into the "To Convert" folder.
   Close them in Excel first. A file that is open in Excel is locked and cannot be read.
3. Double-click ADO_Migration_Tool.exe.
   (If Windows shows a blue "protected your PC" box, click More info, then Run anyway. If your
   computer blocks it completely, tell whoever gave you this tool.)
   Everything below happens on the "Test Case Converter" tab. The "ALM Defect Converter" and
   "Connections" tabs are described in their own sections further down.
4. Check the "ADO Area Path" box at the top. The first part is fixed; type the rest of the path after it
   (for example OSAP\OSAP Pilot Project). That path is written on every test case and must already exist in
   Azure DevOps, or the import will reject it. Leave it blank to use only the fixed first part. The window remembers it.
   Then check the "ADO Iteration Path" box under it, the same way. Test plans for different academic
   years share an Area Path and differ only by iteration (for the OSAP pilot: "OSAP QA\Academic Year
   2026 -2027" or "OSAP QA\Academic Year 2025 - 2026", spelled exactly as ADO shows it). Leave it
   blank to write no iteration. Both boxes are remembered, and both paths must already exist in ADO.
5. Tick the documents to convert. Click "Check Conversion Compatibility" first if you only want to check
   them (writes nothing), then "Convert selected". Converting a document that already has an import
   workbook writes the next version (V2, V3...) beside it; nothing is ever overwritten.
6. The results table shows each document. Yellow = it converted but has review notes, red = skipped
   or failed. Click a row to read the notes and see which source columns were used.
7. The finished import workbooks are in the "Converted to ADO" folder. A summary spreadsheet of every run
   (with all notes) is saved in the "reports" folder. Use the buttons at the bottom of the window to open them.
8. Review the workbook (the review notes, and anything you want to fix by hand in Excel), then either import it
   in Azure DevOps (Test Plans, the suite, Import) one sheet at a time, or click "Upload to ADO..." (below).

UPLOAD TO ADO (instead of the Excel import in Azure DevOps)
The "Upload to ADO..." button sends a reviewed workbook from the "Converted to ADO" folder straight into a test
suite. It sends the workbook exactly as it is, including anything you fixed by hand, so review it first.
* It needs an Azure DevOps personal access token with Work Items (Read & write) and Test Management (Read &
  write), saved on the Connections tab. Until one is saved the button is greyed out.
* Choose the workbook, the sheet (or "every sheet, each into a new suite named after it"), the test plan and the
  suite. "New suite..." makes a suite under the one selected. Then "Check (dry run, sends nothing)", then "Upload".
* Before anything is created it checks that every column matches a Test Case field, that the Area and Iteration
  Paths exist and that the suite is in the plan, and stops if not.
* Pictures named in a Description are attached for you (an expected-result picture to the last step).
* Every test case is read back afterwards and compared with its row; a red row means something came back
  different, and clicking it says what.
* Test cases already uploaded are recognised and skipped, so uploading the same sheet twice creates nothing new.
  Each uploaded test case gets the tag "tc-upload". To recognise it later the tool also keeps a short key: in the
  Test Case field "Upload Key" when the project has one, otherwise in a second tag "tc-upload:..." Do not remove it.
  A test case can only be deleted in Azure DevOps by someone with permission to delete work items there.

THINGS TO KNOW
* Always read the review notes before importing. They flag things the converter cannot decide for you:
  blank expected results, missing requirement IDs, duplicate IDs, steps like "refer to the pre-conditions in 001",
  placeholders in angle brackets, shortened titles, pictures.
* Pictures in a test document cannot be imported by Azure DevOps. The converter saves each picture in
  Converted to ADO\attachments\ and names it in the test case Description. Attach it to the right step in ADO by hand.
* A numbered expected result exactly as long as the numbered steps is spread across them: result 1 on step 1,
  result 2 on step 2, and so on. Anything else stays whole on the last step. The review notes name every case
  this happened to. Check them: if the numbered results are outcomes of the whole scenario rather than one per
  step, move them back to the last step in the workbook before importing.
* In the converted workbook, Description and Pre Condition show <br/> between lines and &amp; for &. That is
  deliberate: those are HTML fields in Azure DevOps, which would otherwise run the lines together. After the
  import ADO shows normal separate lines. If you edit those cells by hand, keep the tags.
* Documents with English and French results in one row give two sheets: "EN Import" and "FR Import".
  Documents with separate EN and FR sheets also give two sheets. Each test case is tagged "English" or
  "French" (the Tags column), because a requirement has only one suite and both languages go into it:
  import or upload the English sheet first, then the French one, into that same suite.
* Every test case gets the project's Automated field: Yes when the document's Automated column says yes,
  otherwise No (a column headed "Automatable" is never read as Yes: it says a test could be automated, not that
  it is). An "Automation Notes" column goes into the Automation Comment field. ADO's own Automation status is
  left at Not Automated; only ADO changes it, when a test case is linked to an automated test.
* Documents with an "Automated (Yes or No)" column give a "Manual" and an "Automated" sheet, so each can go into
  its own suite (a document with EN/FR as well gives four sheets: EN Manual, EN Automated, FR Manual, FR Automated).
  Cases whose Automated cell is blank or says something else ("N/A", "duplicate") are put on the Manual sheet and
  listed in the review notes, so check those. A document where every case says No is not split.
* Some documents are not meant to convert, and the tool now says which. If the result starts with
  "not a test document", it has recognised the file as a decision table, a data-entry template, a table of data
  records, or one scenario written out as prose (a test charter). Those hold testing information but no step-by-step
  test cases, so there is nothing to import: leave the file where your team keeps it and link it from the user story.
  Move it out of the To Convert folder so it stops being reported every run. Nothing needs sending to the maintainer.
* The converter works out each document's layout from its column headings. If a document comes out
  empty, skipped or looks wrong, OR is refused with "no test sheet recognised" when it really is a test document,
  send the document and the text from the Details box to whoever maintains the tool.
* The review notes will tell you if a test-data cell looks like a sign-in (an address and a password). Anyone with
  access to the Azure DevOps project can read a test case Description, so check with your team before importing those.
* These workbooks carry the Government of Ontario sensitivity label. Keep the files on work machines and approved
  locations only. Do not email them to personal accounts.

ALM DEFECT CONVERTER TAB (for whoever is running the defect migration; most testers will not need it)
Copies ALM defects into Azure DevOps as Bug work items, with their attachments, straight from ALM.
* It needs two things the tool cannot provide for you, both set on the Connections tab: an ALM cookie file
  (see GETTING THE ALM COOKIE below; it lasts about an hour) and an Azure DevOps personal access token with
  Work Items (read & write), plus permission to create work items in the project.
* The Area and Iteration Path, the search and the options are remembered in defect_settings.json next to the tool.
* Always press "Dry run (sends nothing)" first. It shows each defect and, when you click one, exactly what its
  Bug would contain. Only "Create Bugs in Azure DevOps" sends anything, and it asks you to confirm first.
* The Area and Iteration Path must already exist in ADO. Create checks them before it starts and stops if one
  does not, so nothing is created in the wrong place.
* Defects already in Azure DevOps are recognised by their ALM ID and skipped, so running the same search twice
  never makes duplicates. Every new Bug arrives in the New state: Azure DevOps does not allow any other.
* "Comments to the Discussion" posts each ALM comment as its own Discussion comment. They appear as posted by
  you, today (Azure DevOps cannot backdate them), so each one starts by saying which ALM comment it was,
  then the ALM author and date.

GETTING THE ALM COOKIE (until an ALM API key is issued, this is how the tool signs in to ALM)
1. Sign in to ALM in your browser as usual.
2. In the same browser, open this address (with your ALM server, domain and project):
     https://<ALM server>/qcbin/rest/domains/<domain>/projects/<project>/defects?page-size=1&login-form-required=y
   It should show one defect as text. This opens the kind of ALM session the tool can use. If it shows an
   authentication error instead, you do not have access to that ALM project yet: ask for it.
3. Press F12, open the Network tab, tick "Disable cache", press F5, and click the "defects?page-size=1..." request.
4. Under Request Headers, right-click Cookie and copy its value. Paste it into a text file (replacing anything
   there) and save it as UTF-8. Choose that file as the Cookie file on the Connections tab. Copy it from this
   request only: a cookie copied from the normal ALM web page, or from another ALM address, is refused even
   while you are signed in.
5. "Test connection" should say "ALM: the cookie works". If it says the cookie has no session for the project's
   data, repeat from step 2; if it says expired, repeat from step 1.
The cookie works like your ALM sign-in for about an hour: keep the file to yourself and clear it when done.

CONNECTIONS TAB (where Azure DevOps and ALM are, and how the tool signs in to them)
* Azure DevOps organisation URL and project, your personal access token, and for the defect migration the ALM
  server, domain, project and cookie file.
* Nothing takes effect until you click Save; the line beside the buttons says "Unsaved changes", "Saved at ..."
  or "All changes saved". "Discard changes" puts the boxes back; "Remove saved token" deletes the token from
  this computer.
* Azure DevOps shows a new token only once. Saved here, it goes to Windows Credential Manager (encrypted under
  your Windows sign-in, on this computer only), never to a file. If you lose one, use Regenerate on it in Azure
  DevOps rather than making a new one. An ADO_PAT environment variable, if set, is used instead of the saved token.
* "Test connection" checks, without changing anything, that the token works and which of Work Items and Test
  Management it can use, and that the ALM cookie still works.

FOLDERS (created next to the exe the first time it runs)
  To Convert       original Excel test documents (put them here)
  Converted to ADO the ADO import workbooks and the attachments folder of pictures
  reports          one summary spreadsheet per run
You can point the window at other folders with the Browse buttons; it remembers your choice.

SOURCE CODE
This zip holds only the finished program. The source code, its history and the notes for whoever maintains the
tool (HANDOVER.md, README.md, CHANGELOG.md) are on GitHub:
  https://github.com/reiner-u/Azure-DevOps-Pilot-Project
Changing the tool and making a release are covered in the how-to 'How to Use Migration Tool - Code and Maintenance'.
