"""Uploading reviewed import workbooks to Azure DevOps Test Plans, through the REST API instead of the Excel import wizard.

The converter writes a workbook; a person reviews it (the review notes, the pairing of results to steps, anything they
fix by hand in Excel); this package sends that workbook, as it stands, to a test suite. It never reads the original test
document, so whatever was corrected in the workbook is what reaches Azure DevOps.

    workbook    reads one sheet of an import workbook back into test cases (title row, step rows, pictures)
    steps_xml   the Steps field: Azure DevOps keeps a test case's steps as XML holding HTML, both ways
    testplans   the Test Plans and Test Case calls: plans, suites, fields, create, add to a suite, read back
    upload      one run: checks first, the duplicate guard, create, pictures on their steps, read back and compare
    cli         python scripts\\upload_test_cases.py (the same engine the window uses)

Proved by hand against our project on Dec 3, 2026 (test cases 191979-191980) before any of this was written.
"""
