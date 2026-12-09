#!/usr/bin/env python3
"""Tests of session.py. Run: python3 -m unittest discover -s scripts -p 'test_*.py' (from the skill folder)."""

import csv
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session  # noqa: E402

REPORT = os.path.join(session.FANOUT, "testdata", "resoneo-report.txt")
EXPORT = os.path.join(session.FANOUT, "testdata", "resoneo-export.json")


def cli(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = session.main(list(argv))
    return code, out.getvalue()


class Session(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.dir = os.path.join(self.tmp, "fanout-2026-12-14")
        self.folder = os.path.join(self.tmp, "captures")
        os.makedirs(self.dir)
        with open(os.path.join(self.dir, "prompts.csv"), "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["id", "lang", "intent", "prompt", "source"])
            writer.writerow(["P01", "fr", "discovery", "Quel CRM pour une marque vendue en grande surface ?", "profile"])
            writer.writerow(["P02", "fr", "price", "Combien coûte un CRM pour marque ?", "profile"])
            writer.writerow(["P03", "fr", "gs1", "QR code GS1 sur mes produits ?", "profile"])

    def test_todo_then_save_then_todo(self):
        _, out = cli("todo", "--dir", self.dir, "--folder", self.folder, "--count", "2", "--json")
        self.assertEqual([p["id"] for p in json.loads(out)["todo"]], ["P01", "P02"])
        _, out = cli("save", "--dir", self.dir, "--folder", self.folder, "--site", "smartqonsumer.com",
                     "--file", REPORT)
        saved = json.loads(out)["saved"][0]
        self.assertTrue(saved["file"].endswith("2026-12-09-P01-1.txt"))
        self.assertEqual((saved["queries"], saved["siteListed"], saved["warnings"]), (2, True, []))
        _, out = cli("save", "--dir", self.dir, "--folder", self.folder, "--site", "smartqonsumer.com",
                     "--file", REPORT)
        self.assertEqual(json.loads(out)["saved"], [])
        _, out = cli("todo", "--dir", self.dir, "--folder", self.folder, "--count", "2", "--json")
        result = json.loads(out)
        self.assertEqual((result["done"], [p["id"] for p in result["todo"]]), (["P01"], ["P02"]))
        _, md = cli("todo", "--dir", self.dir, "--folder", self.folder, "--count", "2")
        self.assertIn("Combien coûte un CRM pour marque ?", md)

    def test_unknown_prompt_and_memory_warning(self):
        other = os.path.join(self.tmp, "x.txt")
        with open(REPORT, encoding="utf-8") as handle:
            text = handle.read().replace("Quel CRM pour une marque vendue en grande surface ?", "crm liste")
        text = text.replace("https://www.smartqonsumer.com/", "https://acme-crm.com/x").replace(
            "\tsmartqonsumer.com\t", "\tacme-crm.com\t")
        with open(other, "w", encoding="utf-8") as handle:
            handle.write(text)
        _, out = cli("save", "--dir", self.dir, "--folder", self.folder, "--site", "smartqonsumer.com",
                     "--brand", "SmartQonsumer", "--file", other)
        saved = json.loads(out)["saved"][0]
        self.assertIn("adhoc-crm-liste", saved["file"])
        self.assertEqual(len(saved["warnings"]), 2)
        self.assertIn("temporary chat", saved["warnings"][1])

    def test_json_export_keeps_listed_prompts_only(self):
        _, out = cli("save", "--dir", self.dir, "--folder", self.folder, "--site", "smartqonsumer.com",
                     "--brand", "SmartQonsumer", "--file", EXPORT)
        result = json.loads(out)
        self.assertEqual((result["notInList"], len(result["saved"])), (1, 1))
        saved = result["saved"][0]
        self.assertTrue(saved["file"].endswith("2026-12-09-P01-1.json"))
        self.assertEqual((saved["queries"], saved["sources"], saved["siteListed"], saved["siteNamed"]),
                         (2, 3, False, None))
        self.assertTrue(any("by name" in w for w in saved["warnings"]))
        self.assertEqual(os.listdir(self.folder), ["2026-12-09-P01-1.json"])  # the private chat is not written
        with open(os.path.join(self.folder, "2026-12-09-P01-1.json"), encoding="utf-8") as handle:
            self.assertNotIn("poème", handle.read())
        _, out = cli("save", "--dir", self.dir, "--folder", self.folder, "--site", "smartqonsumer.com",
                     "--file", EXPORT)
        self.assertEqual((json.loads(out)["saved"], len(json.loads(out)["alreadyThere"])), ([], 1))
        _, out = cli("todo", "--dir", self.dir, "--folder", self.folder, "--count", "2", "--json")
        self.assertEqual(json.loads(out)["done"], ["P01"])

    def test_geo_capture(self):
        capture = os.path.join(os.path.dirname(EXPORT), "geo-capture-chatgpt.json")
        _, out = cli("save", "--dir", self.dir, "--folder", self.folder, "--site", "smartqonsumer.com",
                     "--brand", "SmartQonsumer", "--file", capture)
        result = json.loads(out)
        self.assertNotIn("notInList", result)
        saved = result["saved"][0]
        self.assertTrue(saved["file"].endswith("2026-12-09-P01-1.json"))
        self.assertEqual((saved["queries"], saved["sources"], saved["siteListed"], saved["siteNamed"]),
                         (2, 3, False, True))
        self.assertTrue(any("in no source" in w for w in saved["warnings"]))
        with open(saved["file"], encoding="utf-8") as handle:
            self.assertNotIn("SECRET", handle.read())

    def test_not_a_report(self):
        bad = os.path.join(self.tmp, "bad.txt")
        with open(bad, "w", encoding="utf-8") as handle:
            handle.write("hello")
        with self.assertRaises(SystemExit):
            cli("save", "--dir", self.dir, "--folder", self.folder, "--site", "x.com", "--file", bad)


if __name__ == "__main__":
    unittest.main()
