"""The winget manifests (task R.5): packaging/winget.py."""

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("winget", ROOT / "packaging" / "winget.py")
winget = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(winget)

HASH = "0123456789abcdef" * 4


def test_writes_one_file_per_part(tmp_path):
    written = winget.write_manifests("1.3.1", HASH, tmp_path)
    names = sorted(path.name for path in written)
    assert names == [
        "PapiroPDF.PapiroPDF.installer.yaml",
        "PapiroPDF.PapiroPDF.locale.en-US.yaml",
        "PapiroPDF.PapiroPDF.locale.es-ES.yaml",
        "PapiroPDF.PapiroPDF.yaml",
    ]
    for path in written:
        text = path.read_text(encoding="utf-8")
        assert "PackageVersion: 1.3.1\n" in text
        assert "PackageIdentifier: PapiroPDF.PapiroPDF\n" in text


def test_installer_points_to_the_release_file():
    text = winget.installer_manifest("1.3.1", HASH)
    assert (
        "InstallerUrl: https://github.com/Lehendakari02/Papiro-PDF/releases/download/"
        "v1.3.1/Papiro-PDF-1.3.1-instalador.exe\n"
    ) in text
    assert f"InstallerSha256: {HASH.upper()}\n" in text
    # Installed for the user, without administrator rights (instalador.iss).
    assert "Scope: user\n" in text
    assert "InstallerType: inno\n" in text


def test_product_code_is_the_installer_app_id():
    """winget recognises the installed program by this: keep it with instalador.iss."""
    script = (ROOT / "packaging" / "instalador.iss").read_text(encoding="utf-8")
    app_id = re.search(r"^AppId=\{(\{.+\})$", script, re.MULTILINE).group(1)
    assert f'ProductCode: "{app_id}_is1"' in winget.installer_manifest("1.0.0", HASH)


def test_rejects_a_bad_hash():
    with pytest.raises(ValueError):
        winget.installer_manifest("1.0.0", "not-a-hash")


def test_descriptions_fit_in_winget():
    for texts in winget.LOCALES.values():
        assert 3 <= len(texts["ShortDescription"]) <= 256
        assert 3 <= len(texts["Description"]) <= 10000
