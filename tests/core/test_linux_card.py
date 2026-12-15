"""Tests for signing with a card on Linux (``app.core.linux_card``).

A real card is not needed: SoftHSM (package ``softhsm2``) is a card that lives
in files, made for tests, read with the same PKCS#11 functions as OpenSC
reads the DNIe. The certificate of the tests goes in it, behind a PIN.
"""

import hashlib
import importlib.util
import os
import sys
from pathlib import Path

import pytest

from app.core import linux_card, signature_check, signing, windows_store
from app.core.store_errors import NoCard, SigningCancelled, WrongPin

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "tests" / "ejemplos"
PIN = "4321"


def _card_maker():
    spec = importlib.util.spec_from_file_location(
        "card_for_tests", ROOT / "packaging" / "card_for_tests.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _can_make_a_card() -> bool:
    if not sys.platform.startswith("linux"):
        return False
    try:
        import pkcs11  # noqa: F401
    except ImportError:
        return False
    return _card_maker().softhsm_module() is not None


pytestmark = pytest.mark.skipif(
    not _can_make_a_card(), reason="needs Linux with SoftHSM and python-pkcs11"
)


@pytest.fixture(scope="module")
def card(tmp_path_factory):
    """One card for every test here (a module is started once a program)."""
    names = ("SOFTHSM2_CONF", linux_card.MODULE_SETTING)
    before = {name: os.environ.get(name) for name in names}
    folder = tmp_path_factory.mktemp("tarjeta")
    _card_maker().make_card(folder, EXAMPLES / "certificado-prueba.p12", "prueba", PIN)
    linux_card._tried = False
    linux_card._library = None
    yield
    linux_card._tried = False
    linux_card._library = None
    for name, value in before.items():  # the other tests see no card
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


@pytest.fixture
def pin_typed(card, monkeypatch):
    asked = []

    def answer(pin):
        def ask(name, last_try):
            asked.append(name)
            return pin

        monkeypatch.setattr(linux_card, "ask_pin", ask)

    return answer, asked


def test_without_a_module_there_are_no_cards(monkeypatch, tmp_path):
    monkeypatch.setenv(linux_card.MODULE_SETTING, str(tmp_path / "no-esta.so"))
    assert linux_card.module_path() is None


def test_the_certificate_of_the_card_is_offered(card):
    assert windows_store.is_available()
    found = windows_store.list_certificates()
    assert [one.name for one in found] == ["PERSONA DE PRUEBA FICTICIA - 00000000T"]
    assert found[0].usable


def test_the_pin_is_asked_once_for_several_signatures(pin_typed):
    answer, asked = pin_typed
    answer(PIN)
    thumbprint = windows_store.list_certificates()[0].thumbprint
    digest = hashlib.sha256(b"Papiro PDF").digest()
    with windows_store.OpenKey(thumbprint) as key:
        first = key.sign(digest, "sha256", "rsa")
        second = key.sign(digest, "sha256", "rsa")
    assert len(first) == 256 and first == second  # RSA PKCS#1 v1.5 gives the same
    assert asked == ["PERSONA DE PRUEBA FICTICIA - 00000000T"]


def test_a_wrong_pin_and_a_cancel_are_told_apart(pin_typed):
    answer, _asked = pin_typed
    thumbprint = windows_store.list_certificates()[0].thumbprint
    answer("0000")
    with pytest.raises(WrongPin):
        windows_store.OpenKey(thumbprint)
    answer(None)
    with pytest.raises(SigningCancelled):
        windows_store.OpenKey(thumbprint)


def test_a_certificate_no_longer_in_the_reader(pin_typed):
    answer, _asked = pin_typed
    answer(PIN)
    with pytest.raises(NoCard):
        windows_store.OpenKey("00" * 20)


def test_a_pdf_signed_with_the_card_is_valid(pin_typed, tmp_path):
    answer, _asked = pin_typed
    answer(PIN)
    certificate = windows_store.list_certificates()[0]
    signer = signing.WindowsStoreSigner(certificate)
    target = tmp_path / "firmado.pdf"
    signing.sign_pdf(EXAMPLES / "formulario.pdf", target, signer)
    [report] = signature_check.check_signatures(target)
    assert report.intact
    assert report.signer == "PERSONA DE PRUEBA FICTICIA - 00000000T"


def test_saying_no_in_the_cards_own_window_is_a_cancel():
    # OpenSC asks before each signature with the DNIe's signing key; «No» is a cancel.
    from pkcs11 import exceptions as problems

    with pytest.raises(SigningCancelled):
        linux_card._fail(problems.FunctionRejected())
