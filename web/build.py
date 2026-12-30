"""Makes the web page of Papiro PDF, in every language, in web/site/.

    python web/build.py            the page to publish
    python web/build.py --preview  the same with links that open without a server

Only the standard library. The texts are in web/texts/<language>.json; what it is
and how it is published, in docs/pagina-web.md.
"""

import argparse
import hashlib
import json
import re
import shutil
from html import escape
from pathlib import Path

WEB = Path(__file__).resolve().parent
SITE = WEB / "site"
ADDRESS = "https://papiro.julenuria.es"
# False asks Google not to show the page.
INDEXED = True
REPO = "https://github.com/Lehendakari02/Papiro-PDF"
LATEST = f"{REPO}/releases/latest/download/"
# The names with no version that .github/workflows/ejecutable.yml gives.
DOWNLOADS = {
    "windows": LATEST + "Instalar-Papiro-PDF.exe",
    "mac": LATEST + "Instalar-Papiro-PDF-Mac.dmg",
    "mac_intel": LATEST + "Instalar-Papiro-PDF-Mac-Intel.dmg",
    "linux": LATEST + "Papiro-PDF-Linux.AppImage",
}
# The first one is the front page; the others live in their own folder.
LANGUAGES = ("es", "en", "ca", "eu", "gl")
# Basque declines the name of the system instead of using a word like «for».
BASQUE_FOR = {"Windows": "Windowserako", "Mac": "Macerako", "Linux": "Linuxerako"}


def read_texts(language: str) -> dict:
    return json.loads((WEB / "texts" / f"{language}.json").read_text(encoding="utf-8"))


def address(language: str) -> str:
    return f"{ADDRESS}/" if language == LANGUAGES[0] else f"{ADDRESS}/{language}/"


def fingerprint(name: str) -> str:
    """The file with its content's mark, so that no browser keeps an old one."""
    digest = hashlib.sha256((WEB / "static" / name).read_bytes()).hexdigest()[:8]
    return f"{name}?v={digest}"


def fill(template: str, values: dict) -> str:
    return re.sub(r"\{(\w+)\}", lambda match: values[match[1]], template)


def make_page(language: str, preview: bool = False) -> str:
    texts = read_texts(language)
    root = "" if language == LANGUAGES[0] else "../"
    file = "index.html" if preview else ""

    def href(other: str) -> str:
        return (root + ("" if other == LANGUAGES[0] else f"{other}/") + file) or "./"

    def for_system(system: str) -> str:
        name = BASQUE_FOR[system] if language == "eu" else system
        return texts["download_for"].format(name)

    values = {key: escape(text) for key, text in texts.items() if isinstance(text, str)}
    values |= {name: escape(link) for name, link in DOWNLOADS.items()}
    values |= {
        "lang": language,
        "root": root,
        "url": address(language),
        "repo": REPO,
        "css": fingerprint("web.css"),
        "js": fingerprint("web.js"),
        "share_image": f"{ADDRESS}/{fingerprint('compartir.jpg')}",
        "home_href": href(language),
        "for_windows": escape(for_system("Windows")),
        "for_mac": escape(for_system("Mac")),
        "for_linux": escape(for_system("Linux")),
        "robots": "" if INDEXED else '<meta name="robots" content="noindex">',
        "alternates": "\n".join(
            f'<link rel="alternate" hreflang="{code}" href="{address(other)}">'
            for code, other in [*((x, x) for x in LANGUAGES), ("x-default", LANGUAGES[0])]
        ),
        "language_links": "".join(
            f'<a href="{href(other)}" lang="{other}" hreflang="{other}"'
            f' aria-label="{other.upper()}, {read_texts(other)["name"]}"'
            f' title="{read_texts(other)["name"]}"'
            f"{' aria-current="page"' if other == language else ''}>{other.upper()}</a>"
            for other in LANGUAGES
        ),
        "features_html": "".join(
            f'<figure><img src="{root}img/f{n}.webp" width="1120" height="747" loading="lazy"'
            f' alt="{escape(texts[f"f{n}a"])}">'
            f"<figcaption><h3>{escape(texts[f'f{n}'])}</h3><p>{escape(texts[f'f{n}t'])}</p>"
            "</figcaption></figure>"
            for n in (1, 2, 3, 4)
        ),
        "jsonld": json.dumps(
            {
                "@context": "https://schema.org",
                "@type": "SoftwareApplication",
                "name": "Papiro PDF",
                "description": texts["description"],
                "url": address(language),
                "image": f"{ADDRESS}/icono-192.png",
                "applicationCategory": "BusinessApplication",
                "operatingSystem": "Windows 10, Windows 11, macOS 14, Linux",
                "offers": {"@type": "Offer", "price": "0", "priceCurrency": "EUR"},
            },
            ensure_ascii=False,
        ).replace("<", "\\u003c"),
    }
    for system, key in (("win", "win_s"), ("mac", "mac_s"), ("linux", "linux_s")):
        values[f"{system}_steps"] = "".join(f"<li>{escape(step)}</li>" for step in texts[key])
    return fill((WEB / "template.html").read_text(encoding="utf-8"), values)


def make_lost_page() -> str:
    """The page for an address that does not exist, at any depth: links from the root."""
    texts = read_texts(LANGUAGES[0])
    return (
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="robots" content="noindex"><title>Papiro PDF</title>'
        f'<link rel="stylesheet" href="/{fingerprint("web.css")}"></head>'
        f'<body><main class="wrap lost"><h1>{escape(texts["lost"])}</h1>'
        f'<p><a href="/">{escape(texts["home"])}</a></p></main></body></html>\n'
    )


def build(site: Path = SITE, preview: bool = False) -> None:
    if site.exists():
        shutil.rmtree(site)
    shutil.copytree(WEB / "static", site)
    for language in LANGUAGES:
        folder = site if language == LANGUAGES[0] else site / language
        folder.mkdir(exist_ok=True)
        (folder / "index.html").write_text(make_page(language, preview), encoding="utf-8")
    (site / "404.html").write_text(make_lost_page(), encoding="utf-8")
    (site / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {ADDRESS}/sitemap.xml\n", encoding="utf-8"
    )
    pages = "".join(f"<url><loc>{address(language)}</loc></url>" for language in LANGUAGES)
    (site / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{pages}</urlset>\n',
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true")
    build(preview=parser.parse_args().preview)
    print(f"Hecho: {SITE}")
