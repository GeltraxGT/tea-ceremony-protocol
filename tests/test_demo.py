"""Slice C demo tests: files exist, zero external resources, honest label."""

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


class DemoFilesTest(unittest.TestCase):
    def test_files_exist(self):
        for parts in [("index.html",), ("web", "index.html"), ("web", "tea.js")]:
            self.assertTrue(
                os.path.isfile(os.path.join(ROOT, *parts)),
                "missing " + "/".join(parts),
            )

    def test_root_redirects_to_web(self):
        html = read("index.html")
        self.assertIn("web/", html)

    def test_no_external_urls(self):
        external = re.compile(
            r"https?://|//[a-z0-9.-]+\.[a-z]{2,}|@import|url\(\s*['\"]?https?",
            re.IGNORECASE,
        )
        for parts in [("index.html",), ("web", "index.html"), ("web", "tea.js")]:
            content = read(*parts)
            self.assertIsNone(
                external.search(content),
                "external URL found in " + "/".join(parts),
            )

    def test_no_external_resource_tags(self):
        html = read("web", "index.html")
        for tag in ("<img", "<iframe", "<video", "<audio", "<source"):
            self.assertNotIn(tag, html)
        # The only link is an empty data-URI favicon (suppresses the 404).
        links = re.findall(r'<link[^>]+href="([^"]+)"', html)
        self.assertEqual(links, ["data:,"])
        # The only script is the local simulation file.
        scripts = re.findall(r'<script[^>]+src="([^"]+)"', html)
        self.assertEqual(scripts, ["tea.js"])

    def test_simulation_label_present(self):
        html = read("web", "index.html").lower()
        self.assertIn("in-browser simulation", html)
        self.assertIn("not a security product", html)

    def test_controls_and_accessibility_hooks_present(self):
        html = read("web", "index.html")
        js = read("web", "tea.js")
        # Policy + scenario toggles, loading state, keyboard, reduced motion.
        for marker in ("pol-ceremony", "pol-instant", "pol-pow",
                       "sc-normal", "sc-flood", "loading",
                       "prefers-reduced-motion", "aria-live"):
            self.assertIn(marker, html)
        self.assertIn("keydown", js)
        self.assertIn("prefers-reduced-motion", js)

    def test_ceremony_steps_named(self):
        js = read("web", "tea.js").lower()
        for step in ("greeting", "warming", "temperature", "whisking",
                     "turning", "presenting"):
            self.assertIn(step, js)


if __name__ == "__main__":
    unittest.main()
