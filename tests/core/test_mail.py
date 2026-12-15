"""Tests for the pieces of «Enviar por correo» that do not need Windows."""

import os
import subprocess
import sys
import time
from urllib.parse import parse_qs, urlsplit

import pytest

from app.core import mail
from app.core.settings import Settings


def test_the_subject_is_the_name_of_the_document(tmp_path):
    assert mail.subject_for(tmp_path / "Contrato de alquiler.pdf") == "Contrato de alquiler"


@pytest.mark.parametrize("service", mail.WEB_CHOICES)
def test_every_web_mail_gets_the_subject_with_accents_and_signs(service):
    subject = "Solicitud año 2026 & más"
    address = mail.compose_url(service, subject)
    parts = urlsplit(address)
    if service == mail.OTHER:
        assert parts.scheme == "mailto"
    else:
        assert parts.scheme == "https"
    found = parse_qs(parts.query)
    key = "su" if service == mail.GMAIL else "subject"
    assert found[key] == [subject]


def test_the_choice_is_only_a_known_one(tmp_path):
    settings = Settings(tmp_path / "ajustes.json")
    assert mail.choice(settings) is None
    settings.set(mail.SETTING, "paloma mensajera")
    assert mail.choice(settings) is None
    settings.set(mail.SETTING, mail.GMAIL)
    assert mail.choice(settings) == mail.GMAIL
    assert mail.lighter_wanted(settings)
    settings.set(mail.LIGHTER_SETTING, False)
    assert not mail.lighter_wanted(settings)


def test_a_copy_keeps_the_name_of_the_document(tmp_path):
    first = mail.copy_target(tmp_path, "Factura.pdf")
    second = mail.copy_target(tmp_path, "Factura.pdf")
    assert first.name == second.name == "Factura.pdf"
    assert first != second and first.parent.is_dir()


def test_old_copies_go_and_recent_ones_stay(tmp_path):
    old = mail.copy_target(tmp_path, "viejo.pdf")
    old.write_bytes(b"%PDF")
    recent = mail.copy_target(tmp_path, "nuevo.pdf")
    recent.write_bytes(b"%PDF")
    week_ago = time.time() - 8 * 86400
    os.utime(old.parent, (week_ago, week_ago))
    assert mail.tidy(tmp_path) == 1
    assert not old.exists() and recent.exists()
    assert mail.tidy(tmp_path / "no existe") == 0


@pytest.mark.skipif(sys.platform in ("win32", "darwin"), reason="they have a mail program")
def test_on_linux_there_is_no_mail_program(tmp_path):
    assert mail.default_program() is None
    with pytest.raises(mail.MailError):
        mail.send_with_program(tmp_path / "a.pdf", "a")


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows has a registry")
def test_reading_the_mail_program_of_windows_never_fails():
    name = mail.default_program()
    assert name is None or (isinstance(name, str) and name)


# ---- the Mac (task 7.3b) -----------------------------------------------------


@pytest.mark.parametrize(
    ("handler", "name"),
    [
        (None, "Mail"),  # nobody chose another: the Mac's own
        ("com.apple.mail", "Mail"),
        ("com.microsoft.Outlook", "Outlook"),
        ("com.google.Chrome", None),  # mail on the web: the way of the browser
        ("org.mozilla.thunderbird", None),
    ],
)
def test_on_a_mac_the_mail_program_is_the_one_of_mail_links(monkeypatch, handler, name):
    monkeypatch.setattr(mail.sys, "platform", "darwin")
    monkeypatch.setattr(mail, "mac_mail_handler", lambda: handler)
    assert mail.default_program() == name


def test_on_a_mac_a_file_goes_to_the_mail_program(monkeypatch, tmp_path):
    monkeypatch.setattr(mail.sys, "platform", "darwin")
    monkeypatch.setattr(mail, "mac_mail_handler", lambda: "com.microsoft.Outlook")
    ran = []

    def run(command, **_options):
        ran.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(mail.subprocess, "run", run)
    pdf = tmp_path / "contrato.pdf"
    assert mail.send_with_program(pdf, "contrato") == mail.SUCCESS
    assert ran == [["/usr/bin/open", "-b", "com.microsoft.outlook", str(pdf.absolute())]]
    monkeypatch.setattr(mail, "mac_mail_handler", lambda: "com.google.Chrome")
    with pytest.raises(mail.MailError):
        mail.send_with_program(pdf, "contrato")


@pytest.mark.parametrize(
    ("handler", "name"),
    [
        ("thunderbird.desktop", "Thunderbird"),
        ("org.mozilla.Thunderbird.desktop", "Thunderbird"),
        ("org.gnome.Evolution.desktop", "Evolution"),
        ("org.kde.kmail2.desktop", "KMail"),
        ("firefox.desktop", None),  # mail on the web: the way of the browser
        (None, None),
    ],
)
def test_on_linux_the_mail_program_is_the_one_of_mail_links(monkeypatch, handler, name):
    monkeypatch.setattr(mail.sys, "platform", "linux")
    monkeypatch.setattr(mail.shutil, "which", lambda tool: f"/usr/bin/{tool}")
    monkeypatch.setattr(mail, "linux_mail_handler", lambda: handler)
    assert mail.default_program() == name


def test_on_linux_a_file_goes_to_the_mail_program(monkeypatch, tmp_path):
    monkeypatch.setattr(mail.sys, "platform", "linux")
    monkeypatch.setattr(mail.shutil, "which", lambda tool: f"/usr/bin/{tool}")
    monkeypatch.setattr(mail, "linux_mail_handler", lambda: "thunderbird.desktop")
    ran = []
    answers = [0]

    class Started:
        def __init__(self, command, **_options):
            ran.append(command)

        def wait(self, timeout=None):
            if answers[0] is None and timeout is not None:
                raise subprocess.TimeoutExpired("xdg-email", timeout)
            return answers[0]

    monkeypatch.setattr(mail.subprocess, "Popen", Started)
    pdf = tmp_path / "contrato.pdf"
    assert mail.send_with_program(pdf, "contrato") == mail.SUCCESS
    assert ran == [["xdg-email", "--subject", "contrato", "--attach", str(pdf.absolute())]]
    # Thunderbird was closed: xdg-email waits until it is closed again. The
    # mail is on screen, so it went well (it used to say it failed after a minute).
    answers[0] = None
    assert mail.send_with_program(pdf, "contrato") == mail.SUCCESS
    answers[0] = 3  # xdg-email could not open the program
    assert mail.send_with_program(pdf, "contrato") == 3
    monkeypatch.setattr(mail.shutil, "which", lambda _tool: None)  # no xdg-email
    assert mail.default_program() is None
    with pytest.raises(mail.MailError):
        mail.send_with_program(pdf, "contrato")


@pytest.mark.skipif(sys.platform != "darwin", reason="asks the Mac itself")
def test_asking_the_mac_for_its_mail_program_never_fails():
    handler = mail.mac_mail_handler()
    print("Mail links of this Mac open with:", handler)
    assert handler is None or "." in handler
    assert mail.default_program() in ("Mail", "Outlook", None)
