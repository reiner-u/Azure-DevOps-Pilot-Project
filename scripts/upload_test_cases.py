"""Upload a reviewed import workbook to Azure DevOps Test Plans (dry run unless --create). See uploader/cli.py."""
import sys

from uploader.cli import main

if __name__ == "__main__":
    sys.exit(main())
