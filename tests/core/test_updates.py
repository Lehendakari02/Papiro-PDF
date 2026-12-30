"""Tests for looking for, downloading and installing new versions (no network used)."""

import hashlib
import io
import json
import os
import subprocess
import sys
import urllib.error
import zipfile
from pathlib import Path

import pytest

from app.core import updates
from app.core.updates import (
    Asset,
    Release,
    UpdateCancelled,
    UpdateError,
    apply_portable_update,
    clean_leftovers,
    download,
    fetch_latest,
    installer_command,
    is_newer,
    newer_release,
    parse_release,
    parse_version,
    portable_update_command,
    replace_program,
    unpack_portable,
    wait_for_exit,
)

PREFIX = updates.DOWNLOAD_PREFIX


@pytest.fixture(autouse=True)
def as_on_windows(monkeypatch):
    """These tests describe the Windows releases, on whatever system they run."""
    monkeypatch.setattr(updates, "INSTALLER_SUFFIX", "-instalador.exe")


def test_a_mac_never_takes_the_windows_installer(monkeypatch):
    assert updates.installer_suffix("darwin") == "-mac.dmg"
    assert updates.installer_suffix("win32") == "-instalador.exe"
    monkeypatch.setattr(updates, "INSTALLER_SUFFIX", updates.installer_suffix("darwin"))
    release = parse_release(
        github_release(assets=[github_asset("Papiro-PDF-0.2.0-instalador.exe")])
    )
    assert release.asset(portable=False) is None
    assert not release.ready_for(portable=False)


def test_a_mac_takes_its_dmg_from_a_release(monkeypatch):
    """The files the release attaches (ejecutable.yml): the program never picks
    the copies with a fixed name, meant for links, nor the one for old versions."""
    suffix = updates.installer_suffix("darwin")
    monkeypatch.setattr(updates, "INSTALLER_SUFFIX", suffix)
    names = [
        "Papiro-PDF-0.2.0-instalador.exe",
        "Papiro-PDF-0.2.0-portatil.zip",
        "Instalar-Papiro-PDF.exe",
        "Instalar-Papiro-PDF-Mac.dmg",
        "Instalar-Papiro-PDF-Mac-Intel.dmg",
        "Papiro-PDF-0.2.0-mac.dmg",
        "Papiro-PDF-0.2.0-mac-intel.dmg",
    ]
    release = parse_release(github_release(assets=[github_asset(name) for name in names]))
    assert release.asset(portable=False).name == f"Papiro-PDF-0.2.0{suffix}"
    assert release.ready_for(portable=False)


def github_release(tag="v0.2.0", assets=None, **more):
    return {
        "tag_name": tag,
        "html_url": f"https://github.com/{updates.REPOSITORY}/releases/tag/{tag}",
        "draft": False,
        "prerelease": False,
        "assets": assets if assets is not None else [],
        **more,
    }


def github_asset(name, content=b"x" * 10, digest=True, url=None):
    item = {
        "name": name,
        "browser_download_url": url or f"{PREFIX}v0.2.0/{name}",
        "size": len(content),
    }
    if digest:
        item["digest"] = "sha256:" + hashlib.sha256(content).hexdigest()
    return item


class FakeGitHub:
    """Answers the addresses it was given, like ``urlopen``; remembers what was asked."""

    def __init__(self, answers):
        self.answers = answers
        self.asked = []

    def __call__(self, url, timeout):
        self.asked.append(url)
        answer = self.answers.get(url)
        if answer is None:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer)


# ---- versions ----


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("v0.1.0", (0, 1, 0, 0)),
        ("1.2", (1, 2, 0, 0)),
        (" v2.0.1 ", (2, 0, 1, 0)),
        ("3", (3, 0, 0, 0)),
    ],
)
def test_version_numbers(text, numbers):
    assert parse_version(text) == numbers


@pytest.mark.parametrize("text", ["", "prueba", "v1.2-beta", "1.2.3.4.5", "v", "1..2"])
def test_names_that_are_not_versions(text):
    assert parse_version(text) is None


def test_which_version_is_newer():
    assert is_newer("0.2.0", "0.1.0")
    assert is_newer("v0.10.0", "0.9.9")  # as numbers, not as text
    assert is_newer("1.0", "0.99.99")
    assert not is_newer("0.1.0", "0.1.0")
    assert not is_newer("0.1", "0.1.0")
    assert not is_newer("0.0.9", "0.1.0")
    assert not is_newer("beta", "0.1.0")


# ---- what GitHub says ----


def test_a_release_is_read_with_its_files():
    release = parse_release(
        github_release(
            assets=[
                github_asset("Papiro-PDF-0.2.0-instalador.exe"),
                github_asset("Papiro-PDF-0.2.0-portatil.zip", digest=False),
            ]
        )
    )
    assert release.version == "0.2.0"
    assert release.page.endswith("/releases/tag/v0.2.0")
    assert release.asset(portable=False).name == "Papiro-PDF-0.2.0-instalador.exe"
    assert len(release.asset(portable=False).sha256) == 64
    assert release.asset(portable=True).sha256 == ""


def test_the_fixed_name_copy_is_never_taken_for_updating():
    # Releases also carry "Instalar-Papiro-PDF.exe" for the link that always
    # downloads the latest version; the program updates from the named one.
    release = parse_release(
        github_release(
            assets=[
                github_asset("Instalar-Papiro-PDF.exe"),
                github_asset("Papiro-PDF-0.2.0-instalador.exe"),
            ]
        )
    )
    assert release.asset(portable=False).name == "Papiro-PDF-0.2.0-instalador.exe"
    only_copy = parse_release(github_release(assets=[github_asset("Instalar-Papiro-PDF.exe")]))
    assert only_copy.asset(portable=False) is None


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        github_release(draft=True),
        github_release(prerelease=True),
        github_release(tag="pruebas"),
        {"assets": []},
    ],
)
def test_drafts_tests_and_nonsense_are_not_versions(data):
    assert parse_release(data) is None


def test_files_from_somewhere_else_are_ignored():
    release = parse_release(
        github_release(
            assets=[
                github_asset("Papiro-PDF-0.2.0-instalador.exe", url="https://malo.example/x.exe"),
                {"name": "sin-datos"},
                "texto",
            ]
        )
    )
    assert release.assets == {}
    assert release.asset(portable=False) is None


def test_asking_github_for_the_latest_version():
    github = FakeGitHub({updates.LATEST_URL: json.dumps(github_release()).encode()})
    assert fetch_latest(github).version == "0.2.0"
    assert github.asked == [updates.LATEST_URL]  # nothing else is contacted
    assert newer_release("0.1.0", github).version == "0.2.0"
    assert newer_release("0.2.0", github) is None
    assert newer_release("0.3.0", github) is None


def test_a_version_without_its_files_yet_is_not_announced():
    """GitHub publishes the version first and attaches the files minutes later."""

    def latest(assets):
        data = json.dumps(github_release(assets=assets)).encode()
        return FakeGitHub({updates.LATEST_URL: data})

    installer = github_asset("Papiro-PDF-0.2.0-instalador.exe")
    portable = github_asset("Papiro-PDF-0.2.0-portatil.zip", digest=False)
    sums = github_asset(updates.CHECKSUMS_NAME, digest=False)
    assert newer_release("0.1.0", latest([]), portable=False) is None
    assert newer_release("0.1.0", latest([]), portable=True) is None
    # Only the installer is there: the installed program is told, the portable not yet.
    assert newer_release("0.1.0", latest([installer]), portable=False).version == "0.2.0"
    assert newer_release("0.1.0", latest([installer]), portable=True) is None
    # The file without a fingerprint to check it against is not enough.
    assert newer_release("0.1.0", latest([portable]), portable=True) is None
    assert newer_release("0.1.0", latest([portable, sums]), portable=True).version == "0.2.0"


def test_no_published_version_yet_is_not_an_error():
    assert fetch_latest(FakeGitHub({})) is None  # 404: none yet, or the project is private


def test_no_connection_is_reported():
    github = FakeGitHub({updates.LATEST_URL: OSError("no network")})
    with pytest.raises(UpdateError):
        fetch_latest(github)
    github = FakeGitHub({updates.LATEST_URL: b"<html>not json"})
    with pytest.raises(UpdateError):
        fetch_latest(github)


def test_requests_say_only_the_name_of_the_program(monkeypatch):
    seen = {}

    def fake_urlopen(request, timeout):
        seen["headers"] = dict(request.header_items())
        seen["url"] = request.full_url
        seen["data"] = request.data
        return io.BytesIO(json.dumps(github_release()).encode())

    monkeypatch.setattr(updates.urllib.request, "urlopen", fake_urlopen)
    fetch_latest()
    assert seen["url"] == updates.LATEST_URL
    assert seen["data"] is None
    assert seen["headers"]["User-agent"] == "Papiro-PDF"
    assert set(seen["headers"]) == {"User-agent", "Accept"}


# ---- downloading ----


def published(content, name="Papiro-PDF-0.2.0-instalador.exe", digest=True):
    release = parse_release(github_release(assets=[github_asset(name, content, digest)]))
    return release, release.assets[name]


def test_a_download_that_matches_is_kept(tmp_path):
    content = bytes(range(256)) * 4000
    release, asset = published(content)
    steps = []
    file = download(
        release,
        asset,
        tmp_path / "d",
        lambda got, total: steps.append((got, total)),
        opener=FakeGitHub({asset.url: content}),
    )
    assert file.read_bytes() == content
    assert steps[-1] == (len(content), len(content))
    assert [p.name for p in (tmp_path / "d").iterdir()] == [asset.name]


@pytest.mark.parametrize(
    "received",
    [b"x" * 9, b"x" * 11, b"y" * 10],
    ids=["cut short", "too long", "another file"],
)
def test_a_download_that_does_not_match_is_thrown_away(tmp_path, received):
    release, asset = published(b"x" * 10)
    with pytest.raises(UpdateError):
        download(release, asset, tmp_path, opener=FakeGitHub({asset.url: received}))
    assert list(tmp_path.iterdir()) == []


def test_a_broken_connection_leaves_nothing_behind(tmp_path):
    release, asset = published(b"x" * 10)
    with pytest.raises(UpdateError):
        download(release, asset, tmp_path, opener=FakeGitHub({asset.url: OSError("cut")}))
    assert list(tmp_path.iterdir()) == []


def test_a_download_can_be_cancelled(tmp_path):
    content = b"z" * (1024 * 1024)
    release, asset = published(content)
    with pytest.raises(UpdateCancelled):
        download(
            release,
            asset,
            tmp_path,
            cancelled=lambda: True,
            opener=FakeGitHub({asset.url: content}),
        )
    assert list(tmp_path.iterdir()) == []


def test_without_a_published_fingerprint_nothing_is_installed(tmp_path):
    release, asset = published(b"x" * 10, digest=False)
    github = FakeGitHub({asset.url: b"x" * 10})
    with pytest.raises(UpdateError):
        download(release, asset, tmp_path, opener=github)
    assert asset.url not in github.asked  # not even downloaded


def test_the_sums_file_also_serves_as_fingerprint(tmp_path):
    content = b"programa nuevo"
    name = "Papiro-PDF-0.2.0-portatil.zip"
    sums = f"{'0' * 64}  otro.exe\n{hashlib.sha256(content).hexdigest()}  {name}\n".encode()
    release = parse_release(
        github_release(
            assets=[github_asset(name, content, digest=False), github_asset("SHA256SUMS.txt", sums)]
        )
    )
    asset = release.asset(portable=True)
    github = FakeGitHub({asset.url: content, release.assets["SHA256SUMS.txt"].url: sums})
    assert download(release, asset, tmp_path, opener=github).read_bytes() == content


def test_only_files_of_the_project_are_downloaded(tmp_path):
    release = Release("0.2.0", "", {})
    stranger = Asset("x-instalador.exe", "https://malo.example/x-instalador.exe", 10, "0" * 64)
    with pytest.raises(UpdateError):
        download(release, stranger, tmp_path, opener=FakeGitHub({stranger.url: b"x" * 10}))


# ---- installing ----


def make_program(folder, mark, extra=()):
    (folder / "_internal").mkdir(parents=True)
    (folder / updates.EXE_NAME).write_text(f"programa {mark}")
    (folder / "_internal" / "base.dll").write_text(f"pieza {mark}")
    for name in extra:
        (folder / name).write_text(mark)
    return folder


def test_the_installer_runs_by_itself_and_starts_the_program_again(tmp_path):
    command = installer_command(tmp_path / "i.exe")
    assert command[0] == str(tmp_path / "i.exe")
    assert "/SILENT" in command and "/RELAUNCH=1" in command


def test_the_installer_script_waits_for_the_program_and_starts_it_again():
    from pathlib import Path

    script = (Path(__file__).resolve().parents[2] / "packaging" / "instalador.iss").read_text(
        encoding="utf-8"
    )
    assert "RELAUNCH" in script.upper()
    assert updates.INSTANCE_MUTEX in script


def test_unpacking_the_portable_version(tmp_path):
    archive = tmp_path / "p.zip"
    with zipfile.ZipFile(archive, "w") as packed:
        packed.writestr("Papiro-PDF/Papiro-PDF.exe", "nuevo")
        packed.writestr("Papiro-PDF/_internal/base.dll", "pieza")
        packed.writestr("Papiro-PDF/portable.txt", "")
    program = unpack_portable(archive, tmp_path / "nueva")
    assert program.name == "Papiro-PDF"
    assert (program / "_internal" / "base.dll").read_text() == "pieza"


def test_a_pack_that_writes_outside_its_folder_is_refused(tmp_path):
    archive = tmp_path / "p.zip"
    with zipfile.ZipFile(archive, "w") as packed:
        packed.writestr("../fuera.txt", "malo")
        packed.writestr("Papiro-PDF/Papiro-PDF.exe", "nuevo")
    with pytest.raises(UpdateError):
        unpack_portable(archive, tmp_path / "nueva")
    assert not (tmp_path / "fuera.txt").exists()


@pytest.mark.parametrize("content", [b"no es un zip", None])
def test_a_pack_without_the_program_is_refused(tmp_path, content):
    archive = tmp_path / "p.zip"
    if content is None:
        with zipfile.ZipFile(archive, "w") as packed:
            packed.writestr("LEEME.txt", "nada")
    else:
        archive.write_bytes(content)
    with pytest.raises(UpdateError):
        unpack_portable(archive, tmp_path / "nueva")
    assert not (tmp_path / "nueva").exists()


def test_the_new_version_takes_the_place_of_the_old_and_the_data_stay(tmp_path):
    target = make_program(tmp_path / "Papiro-PDF", "viejo", extra=["sobra.dll", "portable.txt"])
    (target / "datos").mkdir()
    (target / "datos" / "ajustes.json").write_text("mis ajustes")
    new = make_program(tmp_path / "nueva", "nuevo", extra=["portable.txt"])
    (new / "novedad.dll").write_text("nuevo")

    replace_program(new, target, target / "datos" / "actualizacion" / "anterior")

    assert (target / updates.EXE_NAME).read_text() == "programa nuevo"
    assert (target / "_internal" / "base.dll").read_text() == "pieza nuevo"
    assert (target / "novedad.dll").exists()
    assert not (target / "sobra.dll").exists()  # files of the old version do not linger
    assert (target / "datos" / "ajustes.json").read_text() == "mis ajustes"
    assert (target / "portable.txt").read_text() == "viejo"  # the user's own, untouched
    assert (new / updates.EXE_NAME).exists()  # the new one is copied, it is running from there


def test_if_putting_it_in_place_fails_the_old_version_comes_back(tmp_path, monkeypatch):
    target = make_program(tmp_path / "Papiro-PDF", "viejo")
    (target / "datos").mkdir()
    new = make_program(tmp_path / "nueva", "nuevo")
    real_copy = updates.shutil.copy2

    def failing_copy(source, destination):
        real_copy(source, destination)
        raise OSError("disk full")

    monkeypatch.setattr(updates.shutil, "copy2", failing_copy)
    with pytest.raises(UpdateError):
        replace_program(new, target, target / "datos" / "actualizacion" / "anterior")
    assert (target / updates.EXE_NAME).read_text() == "programa viejo"
    assert (target / "_internal" / "base.dll").read_text() == "pieza viejo"


def test_a_new_version_without_the_program_changes_nothing(tmp_path):
    target = make_program(tmp_path / "Papiro-PDF", "viejo")
    (tmp_path / "nueva").mkdir()
    with pytest.raises(UpdateError):
        replace_program(tmp_path / "nueva", target, tmp_path / "copia")
    assert (target / updates.EXE_NAME).read_text() == "programa viejo"


def test_applying_an_update_waits_replaces_and_starts(tmp_path, monkeypatch):
    target = make_program(tmp_path / "Papiro-PDF", "viejo")
    new = make_program(target / "datos" / "actualizacion" / "nueva" / "Papiro-PDF", "nuevo")
    old_program = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.4)"])
    started = []
    monkeypatch.setattr(
        updates.subprocess, "Popen", lambda command, **options: started.append((command, options))
    )
    try:
        assert apply_portable_update(new, target, old_program.pid) is True
        assert old_program.poll() is not None, "it must wait for the old program to end"
    finally:
        old_program.kill()
        old_program.wait()
    assert (target / updates.EXE_NAME).read_text() == "programa nuevo"
    assert started[0][0] == [str(target / updates.EXE_NAME)]
    assert started[0][1]["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"


def test_a_failed_update_still_starts_the_old_program(tmp_path, monkeypatch):
    target = make_program(tmp_path / "Papiro-PDF", "viejo")
    (tmp_path / "vacia").mkdir()
    started = []
    monkeypatch.setattr(updates.subprocess, "Popen", lambda command, **o: started.append(command))
    assert apply_portable_update(tmp_path / "vacia", target, 0) is False
    assert (target / updates.EXE_NAME).read_text() == "programa viejo"
    assert started == [[str(target / updates.EXE_NAME)]]


def test_the_command_that_hands_over_to_the_new_version(tmp_path):
    command = portable_update_command(tmp_path / "nueva", tmp_path / "Papiro-PDF", 1234)
    assert command == [
        str(tmp_path / "nueva" / updates.EXE_NAME),
        updates.APPLY_FLAG,
        str(tmp_path / "Papiro-PDF"),
        "1234",
    ]


def test_waiting_for_a_program_that_is_gone_returns_at_once():
    finished = subprocess.Popen([sys.executable, "-c", "pass"])
    finished.wait()
    assert wait_for_exit(finished.pid, 5) is True
    assert wait_for_exit(0) is True


def test_waiting_gives_up_on_a_program_that_stays(tmp_path):
    staying = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert wait_for_exit(staying.pid, 0.3) is False
    finally:
        staying.kill()
        staying.wait()


def test_leftovers_of_an_update_are_removed(tmp_path):
    (tmp_path / "actualizacion" / "anterior").mkdir(parents=True)
    (tmp_path / "actualizacion" / "x.zip").write_text("x")
    (tmp_path / "ajustes.json").write_text("{}")
    clean_leftovers(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["ajustes.json"]
    clean_leftovers(tmp_path)  # nothing there: no error


# ---- a Mac (task 7.5) --------------------------------------------------------------


def make_bundle(folder: Path, mark: str) -> Path:
    """A small stand-in for ``Papiro-PDF.app``, with a link as real ones have."""
    bundle = folder / updates.MAC_APP_NAME
    program = bundle / updates.MAC_PROGRAM
    program.parent.mkdir(parents=True)
    program.write_text(mark, encoding="utf-8")
    (bundle / "Contents" / "Frameworks").mkdir()
    (bundle / "Contents" / "Frameworks" / "enlace").symlink_to("../MacOS/Papiro-PDF")
    return bundle


def test_the_mac_program_knows_its_bundle():
    found = updates.mac_bundle("/Applications/Papiro-PDF.app/Contents/MacOS/Papiro-PDF")
    assert found == Path("/Applications/Papiro-PDF.app").resolve()
    assert updates.mac_bundle("/usr/bin/python3") is None


def test_a_mac_program_from_the_dmg_or_hidden_copy_does_not_replace_itself(tmp_path):
    assert updates.mac_can_replace(make_bundle(tmp_path, "vieja"))
    assert not updates.mac_can_replace(None)
    assert not updates.mac_can_replace(Path("/Volumes/Papiro PDF/Papiro-PDF.app"))
    hidden = tmp_path / "AppTranslocation" / "X1"
    hidden.mkdir(parents=True)
    assert not updates.mac_can_replace(make_bundle(hidden, "vieja"))


def test_the_new_bundle_takes_the_place_of_the_old_one(tmp_path):
    target = make_bundle(tmp_path / "Aplicaciones", "vieja")
    new = make_bundle(tmp_path / "descarga", "nueva")
    backup = tmp_path / "datos" / "anterior" / updates.MAC_APP_NAME
    updates.replace_bundle(new, target, backup)
    assert (target / updates.MAC_PROGRAM).read_text(encoding="utf-8") == "nueva"
    assert (target / "Contents" / "Frameworks" / "enlace").is_symlink()
    assert (backup / updates.MAC_PROGRAM).read_text(encoding="utf-8") == "vieja"
    assert (new / updates.MAC_PROGRAM).is_file()  # copied: it is the one running


def test_if_the_new_bundle_cannot_be_put_the_old_one_comes_back(tmp_path, monkeypatch):
    target = make_bundle(tmp_path / "Aplicaciones", "vieja")
    new = make_bundle(tmp_path / "descarga", "nueva")
    backup = tmp_path / "datos" / "anterior" / updates.MAC_APP_NAME

    def full_disk(*_args, **_kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(updates.shutil, "copytree", full_disk)
    with pytest.raises(updates.UpdateError):
        updates.replace_bundle(new, target, backup)
    assert (target / updates.MAC_PROGRAM).read_text(encoding="utf-8") == "vieja"


def test_a_bundle_without_the_program_is_refused(tmp_path):
    target = make_bundle(tmp_path / "Aplicaciones", "vieja")
    empty = tmp_path / "descarga" / updates.MAC_APP_NAME
    empty.mkdir(parents=True)
    with pytest.raises(updates.UpdateError):
        updates.replace_bundle(empty, target, tmp_path / "copia")
    assert (target / updates.MAC_PROGRAM).is_file()


def test_the_new_mac_version_replaces_the_old_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(updates, "data_dir", lambda: tmp_path / "datos")
    target = make_bundle(tmp_path / "Aplicaciones", "vieja")
    new = make_bundle(tmp_path / "descarga", "nueva")
    assert updates.apply_mac_update(new, target, process_id=0, start=False)
    assert (target / updates.MAC_PROGRAM).read_text(encoding="utf-8") == "nueva"
    command = updates.mac_update_command(new, target, 42)
    assert command == [str(new / updates.MAC_PROGRAM), updates.APPLY_FLAG, str(target), "42"]


# ---- Linux (task 7.6) ----


def make_appimage(folder: Path, mark: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "Papiro-PDF.AppImage"
    path.write_text(mark, encoding="utf-8")
    path.chmod(0o755)
    return path


def test_linux_takes_the_appimage_of_a_release(monkeypatch):
    suffix = updates.installer_suffix("linux")
    assert suffix == "-linux.AppImage"
    monkeypatch.setattr(updates, "INSTALLER_SUFFIX", suffix)
    names = [
        "Papiro-PDF-0.2.0-instalador.exe",
        "Papiro-PDF-0.2.0-mac.dmg",
        "Papiro-PDF-Linux.AppImage",  # the copy with a fixed name, for links
        "Papiro-PDF-0.2.0-linux.AppImage",
    ]
    release = parse_release(github_release(assets=[github_asset(name) for name in names]))
    assert release.asset(portable=False).name == "Papiro-PDF-0.2.0-linux.AppImage"


def test_the_program_knows_its_appimage(tmp_path):
    appimage = make_appimage(tmp_path, "vieja")
    assert updates.running_appimage({"APPIMAGE": str(appimage)}) == appimage
    assert updates.running_appimage({}) is None
    assert updates.running_appimage({"APPIMAGE": "relativo.AppImage"}) is None
    assert updates.running_appimage({"APPIMAGE": str(tmp_path / "no-esta")}) is None
    assert updates.appimage_can_replace(appimage)
    assert not updates.appimage_can_replace(None)


@pytest.mark.skipif(sys.platform == "win32", reason="Linux file permissions")
def test_an_appimage_in_a_folder_it_cannot_change_does_not_replace_itself(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("the administrator can change any folder")
    appimage = make_appimage(tmp_path / "ajena", "vieja")
    appimage.parent.chmod(0o555)
    try:
        assert not updates.appimage_can_replace(appimage)
    finally:
        appimage.parent.chmod(0o755)


def test_the_new_appimage_takes_the_place_of_the_old(tmp_path, monkeypatch):
    monkeypatch.setattr(updates, "data_dir", lambda: tmp_path / "datos")
    target = make_appimage(tmp_path / "Descargas", "vieja")
    new = make_appimage(tmp_path / "datos" / "actualizacion", "nueva")
    command = updates.appimage_update_command(new, target, 42)
    assert command == [str(new), updates.APPLY_FLAG, str(target), "42"]
    assert updates.apply_appimage_update(new, target, process_id=0, start=False)
    assert target.read_text(encoding="utf-8") == "nueva"
    if sys.platform != "win32":
        assert os.access(target, os.X_OK)
    backup = tmp_path / "datos" / "actualizacion" / "anterior" / target.name
    assert backup.read_text(encoding="utf-8") == "vieja"
    assert not list(target.parent.glob(".*nueva"))


def test_if_the_new_appimage_cannot_be_put_the_old_one_stays(tmp_path, monkeypatch):
    target = make_appimage(tmp_path / "Descargas", "vieja")
    new = make_appimage(tmp_path / "descarga", "nueva")

    def full_disk(*_args, **_kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(updates.os, "replace", full_disk)
    with pytest.raises(updates.UpdateError):
        updates.replace_appimage(new, target, tmp_path / "copia" / target.name)
    assert target.read_text(encoding="utf-8") == "vieja"
    assert not list(target.parent.glob(".*nueva"))
    with pytest.raises(updates.UpdateError):
        updates.replace_appimage(tmp_path / "no-esta", target, tmp_path / "copia" / "x")
