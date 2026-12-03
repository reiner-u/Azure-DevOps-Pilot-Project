"""Upload a reviewed import workbook to Azure DevOps Test Plans. A dry run unless --create is given.

    python scripts\\upload_test_cases.py --plans
    python scripts\\upload_test_cases.py --suites <plan id>
    python scripts\\upload_test_cases.py <workbook.xlsx> --sheet "EN Import" --plan <id> --suite <id> [--create]
    python scripts\\upload_test_cases.py <workbook.xlsx> --all-sheets --plan <id> --suite <parent id> [--create]

--all-sheets puts every import sheet in its own suite, named after the sheet, under --suite (made when missing).
The token comes from ADO_PAT or Windows Credential Manager (save it on the window's Connections tab); the organisation
and project from the Connections tab's settings, or scripts/ado_config.json.
"""
import argparse
import os
import sys

from defects import ado, credential_store

from . import workbook
from .upload import Uploader


def connection():
    try:
        from converter_ui import connection_settings
        config = connection_settings.load().ado_config()
    except Exception:
        config = ado.load_config()
    token = ado.find_token(credential_store)[0]
    return ado.AdoSession(config, token=token, dry_run=False) if token else ado.AdoSession(config, dry_run=True)


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("workbook", nargs="?")
    parser.add_argument("--sheet")
    parser.add_argument("--all-sheets", action="store_true")
    parser.add_argument("--plan", type=int)
    parser.add_argument("--suite", type=int)
    parser.add_argument("--create", action="store_true", help="really create the test cases (otherwise a dry run)")
    parser.add_argument("--plans", action="store_true", help="list the project's test plans")
    parser.add_argument("--suites", type=int, metavar="PLAN", help="list a plan's suites")
    parser.add_argument("--ledger", default=os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), "reports", "uploaded_test_cases.jsonl"))
    return parser


def print_run(run):
    for r in run.results:
        line = f"  row {r.row}: {r.status}" + (f" #{r.work_item_id}" if r.work_item_id else "") + f"  {r.title[:70]}"
        print(line)
        for note in r.notes + r.mismatches:
            print("      " + note)
    for note in run.notes:
        print("Note:", note)
    print(run.summary())


def main(argv=None):
    args = build_parser().parse_args(argv)
    session = connection()
    uploader = Uploader(session, ledger_path=args.ledger)
    if args.plans:
        for plan_id, name in uploader.api.plans():
            print(f"{plan_id}\t{name}")
        return 0
    if args.suites:
        for suite_id, name, depth, _parent in uploader.api.suites(args.suites):
            print(f"{suite_id}\t{'  ' * depth}{name}")
        return 0
    if not (args.workbook and args.plan and args.suite and (args.sheet or args.all_sheets)):
        build_parser().error("give a workbook, --sheet or --all-sheets, --plan and --suite")
    if args.create and not session.token:
        print("No token: save one on the Connections tab or set ADO_PAT.")
        return 1
    sheets = [args.sheet] if args.sheet else [name for name, _count in workbook.import_sheets(args.workbook)]
    for sheet in sheets:
        suite = args.suite if args.sheet else uploader.suite_for_sheet(args.plan, args.suite, sheet, args.create)
        print(f"\n{sheet} -> suite {suite if suite else '(new, made on --create)'}")
        print_run(uploader.run(args.workbook, sheet, args.plan, suite, create=args.create))
    return 0


if __name__ == "__main__":
    sys.exit(main())
