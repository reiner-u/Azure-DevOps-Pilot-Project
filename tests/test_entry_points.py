"""Every script you run by name must at least compile.

The packages are covered by the other tests, but the entry scripts in scripts/ (migrate_defects.py, alm_check.py and
the rest) are run, not imported, so a broken one used to pass the whole suite and fail only on the user's machine.
"""
import glob
import os
import py_compile
import unittest

import _paths  # noqa: F401

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")


class EntryScriptsCompile(unittest.TestCase):
    def test_every_script_in_scripts_compiles(self):
        found = sorted(glob.glob(os.path.join(SCRIPTS, "*.py")))
        self.assertTrue(found, "no scripts found")
        for path in found:
            with self.subTest(script=os.path.basename(path)):
                py_compile.compile(path, doraise=True)
