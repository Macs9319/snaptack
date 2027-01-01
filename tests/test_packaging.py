import importlib.machinery
import importlib.util
import subprocess
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
loader = importlib.machinery.SourceFileLoader(
    "ppa_source", str(ROOT / "packaging/ppa-source"))
ppa = importlib.util.module_from_spec(
    importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(ppa)

KEY = """-----BEGIN PGP PUBLIC KEY BLOCK-----

mQINBFl8
=abcd
-----END PGP PUBLIC KEY BLOCK-----
"""


class UpdateSource(unittest.TestCase):
    def test_source_names_the_ppa_and_carries_its_key(self):
        text = ppa.source("someone", "snaptack", KEY)
        self.assertIn(
            "URIs: https://ppa.launchpadcontent.net/someone/snaptack/ubuntu/\n", text)
        self.assertIn("Suites: resolute\n", text)
        key = text.split("Signed-By:\n")[1].splitlines()
        self.assertEqual(key[:3], [" -----BEGIN PGP PUBLIC KEY BLOCK-----", " .",
                                   " mQINBFl8"])
        self.assertTrue(all(line.startswith(" ") for line in key))

    def test_only_the_main_key_is_compared(self):
        listing = ("pub:-:4096:1:A:1:::-:::s:\nfpr:::::::::MAIN:\n"
                   "sub:-:4096:1:B:1::::::e:\nfpr:::::::::OTHER:\n")
        with mock.patch.object(
                subprocess, "run", return_value=mock.Mock(stdout=listing)):
            self.assertEqual(ppa.fingerprints(KEY), ["MAIN"])


if __name__ == "__main__":
    unittest.main()
