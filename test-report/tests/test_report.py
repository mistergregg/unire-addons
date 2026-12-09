"""Run: python3 -m unittest discover -s test-report/tests  (from the repo root)."""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(HERE, "..", "bin", "unire-report")
FIX = os.path.join(HERE, "fixtures")

loader = importlib.machinery.SourceFileLoader("unire_report", CLI)
spec = importlib.util.spec_from_loader("unire_report", loader)
ur = importlib.util.module_from_spec(spec)
loader.exec_module(ur)


def build(*subdirs):
    found = ur.find_reports([os.path.join(FIX, d) for d in subdirs])
    return ur.build(found, FIX)


class ReportTests(unittest.TestCase):
    def test_pytest_junit_and_cobertura(self):
        r = build("pytest")
        t = r["tests"]
        self.assertEqual((t["total"], t["passed"], t["failed"], t["error"], t["skipped"]), (5, 2, 1, 1, 1))
        failed = [c for c in t["cases"] if c["status"] == "failed"][0]
        self.assertEqual((failed["suite"], failed["name"]), ("test_calc", "test_add_wrong"))
        self.assertIn("assert 3 == 4", failed["message"])
        self.assertIn("AssertionError", failed["detail"])
        cov = r["coverage"]
        self.assertEqual(cov["lines"], {"covered": 18, "total": 22})
        calc = [f for f in cov["files"] if f["name"] == "calc.py"][0]
        self.assertEqual(calc["lines"]["total"], 8)
        self.assertEqual(calc["missing"], "7, 10")

    def test_surefire_and_jacoco(self):
        r = build("surefire", "jacoco")
        t = r["tests"]
        self.assertEqual((t["total"], t["passed"], t["failed"], t["error"], t["skipped"]), (5, 2, 1, 1, 1))
        self.assertTrue(any(c["name"] == "boom" and c["status"] == "error" and "kaboom" in c["message"] for c in t["cases"]))
        files = r["coverage"]["files"]
        self.assertEqual(files[0]["name"], "demo/Calc.java")
        self.assertEqual(files[0]["lines"], {"covered": 3, "total": 4})
        self.assertEqual(files[0]["missing"], "5")
        self.assertEqual(files[0]["branches"], {"covered": 1, "total": 2})

    def test_lcov(self):
        cov = build("lcov")["coverage"]
        by = {f["name"]: f for f in cov["files"]}
        self.assertEqual(by["src/app.js"]["lines"], {"covered": 3, "total": 5})
        self.assertEqual(by["src/app.js"]["missing"], "3-4")
        self.assertEqual(by["src/app.js"]["branches"], {"covered": 1, "total": 2})
        self.assertEqual(cov["lines"], {"covered": 5, "total": 7})
        self.assertEqual(cov["files"][0]["name"], "src/app.js")  # lowest coverage first

    def test_sniffing_ignores_other_xml(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "other.xml"), "w") as f:
                f.write('<?xml version="1.0"?><project><name>x</name></project>')
            with open(os.path.join(d, "bad.xml"), "w") as f:
                f.write("<testsuite><testcase")
            self.assertEqual([k for _, k in ur.find_reports([d])], ["junit"])  # the broken one is found by name of root
            r = ur.build(ur.find_reports([d]), d)
            self.assertNotIn("tests", r)  # and skipped when it cannot be read

    def test_cli_writes_the_report_and_a_summary(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "unire-report.json")
            p = subprocess.run([sys.executable, CLI, "-o", out, FIX], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("Tests: 10", p.stdout)
            self.assertIn("Coverage: lines", p.stdout)
            with open(out) as f:
                self.assertEqual(json.load(f)["unireReport"], 1)

    def test_cli_says_what_to_do_when_there_is_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            p = subprocess.run([sys.executable, CLI, d], capture_output=True, text=True)
            self.assertEqual(p.returncode, 2)
            self.assertIn("--junitxml", p.stderr)


if __name__ == "__main__":
    unittest.main()
