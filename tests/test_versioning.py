"""Tests for pure-stdlib PEP 440 version parsing and specifier matching."""

import unittest

from notebook_doctor.versioning import ParsedVersion, matches_specifier, normalize_name


class TestVersioning(unittest.TestCase):
    def test_normalize_name(self) -> None:
        self.assertEqual(normalize_name("scikit_learn"), "scikit-learn")
        self.assertEqual(normalize_name("Jupyter.Client"), "jupyter-client")
        self.assertEqual(normalize_name("my__pkg..Name"), "my-pkg-name")

    def test_version_ordering_and_equality(self) -> None:
        self.assertEqual(ParsedVersion.parse("2.0"), ParsedVersion.parse("2.0.0"))
        self.assertLess(ParsedVersion.parse("2.0.0a1"), ParsedVersion.parse("2.0.0rc1"))
        self.assertLess(ParsedVersion.parse("2.0.0rc1"), ParsedVersion.parse("2.0.0"))
        self.assertLess(ParsedVersion.parse("2.0.0"), ParsedVersion.parse("2.0.0.post1"))
        self.assertLess(ParsedVersion.parse("1.26.4"), ParsedVersion.parse("2.0.0"))
        self.assertEqual(ParsedVersion.parse("2.3.0+cu121"), ParsedVersion.parse("2.3.0"))

    def test_specifier_ranges(self) -> None:
        self.assertTrue(matches_specifier("2.1.0", ">=2.0"))
        self.assertTrue(matches_specifier("2.0.3", "<2.2.2"))
        self.assertFalse(matches_specifier("2.2.2", "<2.2.2"))
        self.assertTrue(matches_specifier("2.1.5", ">=2.0,<2.2.2"))
        self.assertFalse(matches_specifier("1.26.4", ">=2.0,<2.2.2"))
        self.assertTrue(matches_specifier("2.3.0+cpu", ">=2.3.0"))

    def test_wildcard_and_compatible_release(self) -> None:
        self.assertTrue(matches_specifier("2.0.3", "==2.0.*"))
        self.assertFalse(matches_specifier("2.1.0", "==2.0.*"))
        self.assertTrue(matches_specifier("2.2.5", "~=2.2.2"))
        self.assertFalse(matches_specifier("2.3.0", "~=2.2.2"))
        self.assertFalse(matches_specifier("2.2.1", "~=2.2.2"))


if __name__ == "__main__":
    unittest.main()
