"""Write the winget manifests of a version of Papiro PDF (task R.5).

Usage (GitHub Actions does it, see .github/workflows/winget.yml):
    python packaging/winget.py VERSION SHA256 FOLDER

winget is the program installer that comes with Windows 10 and 11
(``winget install PapiroPDF.PapiroPDF``). Its catalogue is the repository
microsoft/winget-pkgs: each version of a program is a folder with these small
YAML files. They are only needed for the first version sent there; the later
ones are made from the previous one by ``wingetcreate update``.

The texts are written here by hand (no YAML library: the files are simple).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IDENTIFIER = "PapiroPDF.PapiroPDF"
# winget-pkgs refuses old schemas (1.10.0 was refused on 2027-01-01, the minimum was 1.12).
# The ones there are: microsoft/winget-cli, schemas/JSON/manifests.
MANIFEST_VERSION = "1.28.0"
REPO = "https://github.com/Lehendakari02/Papiro-PDF"
SCHEMA = (
    "# yaml-language-server: $schema=https://aka.ms/winget-manifest.{kind}.{version}.schema.json"
)

TAGS = ["pdf", "pdf-editor", "pdf-reader", "annotate", "sign", "forms", "ocr", "open-source"]

LOCALES = {
    "es-ES": {
        "ShortDescription": (
            "Editor de PDF gratuito y libre: lee, anota, edita, rellena, firma y organiza tus PDF."
        ),
        "Description": (
            "Papiro PDF es un editor de PDF gratuito, sin anuncios y de código abierto. "
            "Sirve para leer, subrayar y anotar, cambiar el texto como en Word, rellenar "
            "formularios, firmar a mano o con certificado digital (FNMT, DNIe), reconocer el "
            "texto de documentos escaneados y unir, dividir u ordenar páginas. "
            "Todo funciona en el ordenador: sin cuentas y sin enviar los documentos a internet."
        ),
    },
    "en-US": {
        "ShortDescription": (
            "Free and open-source PDF editor: read, annotate, edit, fill in and sign your PDFs."
        ),
        "Description": (
            "Papiro PDF is a free, ad-free and open-source PDF editor. Read, highlight and "
            "annotate, edit the text as in Word, fill in forms, sign by hand or with a digital "
            "certificate, recognise the text of scanned documents (OCR) "
            "and merge, split or reorder pages. "
            "Everything works on your computer: no accounts, and your documents are never "
            "sent anywhere."
        ),
    },
}
DEFAULT_LOCALE = "es-ES"


def installer_app_id() -> str:
    """The AppId of the Inno Setup installer: Windows lists the program by it."""
    text = (ROOT / "packaging" / "instalador.iss").read_text(encoding="utf-8")
    found = re.search(r"^AppId=\{(\{[0-9A-F-]+\})\s*$", text, re.MULTILINE)
    if not found:
        raise ValueError("AppId not found in packaging/instalador.iss")
    return found.group(1)


def installer_url(version: str) -> str:
    return f"{REPO}/releases/download/v{version}/Papiro-PDF-{version}-instalador.exe"


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def version_manifest(version: str) -> str:
    return "\n".join(
        [
            SCHEMA.format(kind="version", version=MANIFEST_VERSION),
            f"PackageIdentifier: {IDENTIFIER}",
            f"PackageVersion: {version}",
            f"DefaultLocale: {DEFAULT_LOCALE}",
            "ManifestType: version",
            f"ManifestVersion: {MANIFEST_VERSION}",
            "",
        ]
    )


def installer_manifest(version: str, sha256: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F]{64}", sha256):
        raise ValueError(f"not a SHA-256: {sha256!r}")
    return "\n".join(
        [
            SCHEMA.format(kind="installer", version=MANIFEST_VERSION),
            f"PackageIdentifier: {IDENTIFIER}",
            f"PackageVersion: {version}",
            "InstallerType: inno",
            "Scope: user",
            "InstallModes:",
            "- interactive",
            "- silent",
            "- silentWithProgress",
            "UpgradeBehavior: install",
            "FileExtensions:",
            "- pdf",
            f"ProductCode: {_quote(installer_app_id() + '_is1')}",
            "Installers:",
            "- Architecture: x64",
            f"  InstallerUrl: {installer_url(version)}",
            f"  InstallerSha256: {sha256.upper()}",
            "ManifestType: installer",
            f"ManifestVersion: {MANIFEST_VERSION}",
            "",
        ]
    )


def locale_manifest(version: str, locale: str) -> str:
    texts = LOCALES[locale]
    kind = "defaultLocale" if locale == DEFAULT_LOCALE else "locale"
    lines = [
        SCHEMA.format(kind=kind, version=MANIFEST_VERSION),
        f"PackageIdentifier: {IDENTIFIER}",
        f"PackageVersion: {version}",
        f"PackageLocale: {locale}",
        "Publisher: Papiro PDF",
        f"PublisherUrl: {REPO}",
        f"PublisherSupportUrl: {REPO}/issues",
        "PackageName: Papiro PDF",
        f"PackageUrl: {REPO}",
        "License: AGPL-3.0",
        f"LicenseUrl: {REPO}/blob/main/LICENSE",
        f"ShortDescription: {_quote(texts['ShortDescription'])}",
        f"Description: {_quote(texts['Description'])}",
        "Tags:",
        *(f"- {tag}" for tag in TAGS),
        f"ReleaseNotesUrl: {REPO}/releases/tag/v{version}",
        f"ManifestType: {kind}",
        f"ManifestVersion: {MANIFEST_VERSION}",
        "",
    ]
    return "\n".join(lines)


def write_manifests(version: str, sha256: str, folder: Path) -> list[Path]:
    """The files of one version, in ``folder`` (the layout of winget-pkgs is not needed)."""
    folder.mkdir(parents=True, exist_ok=True)
    files = {
        f"{IDENTIFIER}.yaml": version_manifest(version),
        f"{IDENTIFIER}.installer.yaml": installer_manifest(version, sha256),
    }
    for locale in LOCALES:
        files[f"{IDENTIFIER}.locale.{locale}.yaml"] = locale_manifest(version, locale)
    written = []
    for name, text in files.items():
        path = folder / name
        path.write_text(text, encoding="utf-8", newline="\n")
        written.append(path)
    return written


def main(args: list[str]) -> int:
    if len(args) != 3:
        print(__doc__)
        return 2
    version, sha256, folder = args
    for path in write_manifests(version, sha256, Path(folder)):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
