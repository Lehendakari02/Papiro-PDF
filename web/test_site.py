"""Checks of the web page: python -m unittest discover web"""

import re
import struct
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

import build

MAX_SHARE_BYTES = 300 * 1024  # WhatsApp stops showing heavier pictures.


class Links(HTMLParser):
    def __init__(self, page: str) -> None:
        super().__init__()
        self.links, self.ids, self.metas = [], set(), {}
        self.feed(page)

    def handle_starttag(self, tag: str, attrs: list) -> None:
        found = dict(attrs)
        self.links += [found[name] for name in ("href", "src") if name in found]
        self.ids.add(found.get("id"))
        if tag == "meta":
            self.metas[found.get("property") or found.get("name")] = found.get("content")


def jpeg_size(path: Path) -> tuple[int, int]:
    data, at = path.read_bytes(), 2
    while data[at + 1] not in (0xC0, 0xC1, 0xC2):
        at += 2 + struct.unpack(">H", data[at + 2 : at + 4])[0]
    height, width = struct.unpack(">HH", data[at + 5 : at + 9])
    return width, height


class SiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.site = Path(cls.temporary.name) / "site"
        build.build(cls.site)
        cls.pages = {
            language: cls.site / ("" if language == "es" else language) / "index.html"
            for language in build.LANGUAGES
        }

    def test_every_language_has_the_same_texts(self) -> None:
        spanish = build.read_texts("es")
        for language in build.LANGUAGES:
            with self.subTest(language):
                texts = build.read_texts(language)
                self.assertEqual(texts.keys(), spanish.keys())
                for key, text in texts.items():
                    self.assertTrue(text, key)
                    if isinstance(text, list):
                        self.assertEqual(len(text), len(spanish[key]), key)

    def test_every_link_of_the_page_leads_somewhere(self) -> None:
        for language, page in self.pages.items():
            found = Links(page.read_text(encoding="utf-8"))
            for link in found.links:
                with self.subTest(language, link=link):
                    if link.startswith("https://"):
                        continue
                    if link.startswith("#"):
                        self.assertIn(link[1:], found.ids)
                        continue
                    target = page.parent / link.split("?")[0]
                    if link.endswith("/"):
                        target /= "index.html"
                    self.assertTrue(target.is_file())

    def test_downloads_are_the_ones_of_the_readme(self) -> None:
        readme = (build.WEB.parent / "README.md").read_text(encoding="utf-8")
        for language, page in self.pages.items():
            links = Links(page.read_text(encoding="utf-8")).links
            for link in build.DOWNLOADS.values():
                with self.subTest(language, link=link):
                    self.assertIn(link, links)
                    self.assertIn(link, readme)

    def test_the_shared_link_has_its_picture(self) -> None:
        for language, page in self.pages.items():
            with self.subTest(language):
                metas = Links(page.read_text(encoding="utf-8")).metas
                for key in ("og:title", "og:description", "og:url"):
                    self.assertTrue(metas.get(key), key)
                self.assertEqual(metas["twitter:card"], "summary_large_image")
                picture = metas["og:image"]
                self.assertTrue(picture.startswith(build.ADDRESS + "/"))
                file = self.site / picture[len(build.ADDRESS) + 1 :].split("?")[0]
                self.assertLess(file.stat().st_size, MAX_SHARE_BYTES)
                size = (int(metas["og:image:width"]), int(metas["og:image:height"]))
                self.assertEqual(jpeg_size(file), size)

    def test_nothing_is_loaded_from_outside(self) -> None:
        """The page promises no cookies and no record of visits: nobody else is asked."""
        for page in self.pages.values():
            text = page.read_text(encoding="utf-8")
            self.assertEqual(re.findall(r'src(?:set)?="https?:[^"]*', text), [])
        style = (self.site / "web.css").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"url\(https?:[^)]*|@import", style), [])


if __name__ == "__main__":
    unittest.main()
