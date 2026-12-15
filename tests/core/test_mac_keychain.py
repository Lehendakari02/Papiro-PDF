"""Tests for the bridge to the Keychain of the Mac (task 7.4).

The tests marked ``mac_only`` make a throw-away keychain on the test machine,
put a throw-away certificate in it (as opening its .p12 does), sign with it
through the Mac and take everything away. They run on GitHub's Macs; elsewhere
they are skipped. The work runs in another process with a time limit: if the
Mac ever showed a window to ask for permission, the test fails instead of
waiting for ever (and a new process reads the keychains made for the test).
"""

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from app.core import mac_keychain, windows_store
from app.core.store_errors import StoreError
from tests import certificates

mac_only = pytest.mark.skipif(sys.platform != "darwin", reason="needs the Keychain of a Mac")
ROOT = Path(__file__).resolve().parents[2]
KEYCHAIN_PASSWORD = "papiro-prueba"


@pytest.mark.skipif(sys.platform == "darwin", reason="checks the answer outside a Mac")
def test_outside_a_mac_it_says_so_instead_of_failing_badly():
    assert not mac_keychain.is_available()
    with pytest.raises(StoreError):
        mac_keychain.store_certificates(mac_keychain.PERSONAL_STORE)
    with pytest.raises(StoreError):
        mac_keychain.OpenKey("00" * 20)


def security(*arguments: str) -> str:
    return subprocess.run(
        ["/usr/bin/security", *arguments], capture_output=True, text=True, check=True
    ).stdout


def search_list() -> list[str]:
    listed = security("list-keychains", "-d", "user").splitlines()
    return [line.strip().strip('"') for line in listed]


@pytest.fixture(params=["rsa", "ec"])
def in_the_keychain(request, tmp_path):
    """A throw-away certificate with its key in a throw-away keychain of the Mac."""
    keychain = str(tmp_path / "papiro-prueba.keychain-db")
    before = search_list()
    security("create-keychain", "-p", KEYCHAIN_PASSWORD, keychain)
    try:
        security("set-keychain-settings", keychain)  # never locks by itself
        security("unlock-keychain", "-p", KEYCHAIN_PASSWORD, keychain)
        security("list-keychains", "-d", "user", "-s", keychain, *before)
        key = certificates.new_key(request.param)
        name = f"Papiro-PDF prueba {request.param}"
        certificate = certificates.make_certificate(name, key)
        p12 = tmp_path / "prueba.p12"
        p12.write_bytes(certificates.make_p12(name, key, certificate))
        # -A: any program may use the key without asking (only in this test).
        security("import", str(p12), "-k", keychain, "-P", certificates.PASSWORD, "-A")
        security(
            "set-key-partition-list",
            "-S",
            "apple-tool:,apple:,unsigned:",
            "-s",
            "-k",
            KEYCHAIN_PASSWORD,
            keychain,
        )
        yield windows_store.describe(certificates.der(certificate)), keychain
    finally:
        security("list-keychains", "-d", "user", "-s", *before)
        security("delete-keychain", keychain)


def in_another_process(code: str) -> dict:
    """Run ``code`` (which prints one JSON line) in a new Python, at most a minute."""
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code)],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=ROOT,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


@mac_only
def test_the_mac_offers_its_keychain():
    assert mac_keychain.is_available()
    assert windows_store.is_available()  # the rest of the program asks here


@mac_only
def test_a_certificate_of_the_keychain_is_listed(in_the_keychain):
    installed, _keychain = in_the_keychain
    # In a new process, as when the program starts: a running one keeps the list
    # of keychains it read first (a person's certificate goes to the login one).
    listed = in_another_process(
        """
        import json
        from app.core import windows_store
        print(json.dumps({c.thumbprint: [c.name, c.usable]
                          for c in windows_store.list_certificates()}))
        """
    )
    assert listed.get(installed.thumbprint) == [installed.name, True]


@mac_only
def test_signing_a_pdf_with_a_certificate_of_the_keychain(in_the_keychain, sample, tmp_path):
    installed, _keychain = in_the_keychain
    target = tmp_path / "firmado.pdf"
    answer = in_another_process(
        f"""
        import json
        from asn1crypto import x509
        from pyhanko.pdf_utils.reader import PdfFileReader
        from pyhanko.sign.validation import validate_pdf_signature
        from pyhanko_certvalidator import ValidationContext
        from app.core import windows_store
        from app.core.signing import WindowsStoreSigner, sign_pdf

        (found,) = [c for c in windows_store.list_certificates()
                    if c.thumbprint == {installed.thumbprint!r}]
        signer = WindowsStoreSigner(found)
        with signer.key_kept_open():  # several documents, one question
            sign_pdf({str(sample("formulario.pdf"))!r}, {str(target)!r}, signer)
        with open({str(target)!r}, "rb") as handle:
            (signature,) = PdfFileReader(handle).embedded_signatures
            trusted = x509.Certificate.load(found.der)
            status = validate_pdf_signature(signature, ValidationContext(trust_roots=[trusted]))
            print(json.dumps({{"intact": status.intact, "valid": status.valid,
                              "trusted": status.trusted,
                              "same": signature.signer_cert.dump() == found.der}}))
        """
    )
    assert answer == {"intact": True, "valid": True, "trusted": True, "same": True}


@mac_only
def test_a_certificate_no_longer_there_gives_a_clear_error(in_the_keychain):
    installed, keychain = in_the_keychain
    security("delete-keychain", keychain)
    security("create-keychain", "-p", KEYCHAIN_PASSWORD, keychain)  # for the fixture to remove
    with pytest.raises(StoreError):
        windows_store.sign_digest(installed.thumbprint, b"\0" * 32, "sha256", "rsa")


@mac_only
def test_the_mac_knows_authorities_to_complete_the_chain():
    roots = windows_store.store_certificates(windows_store.ROOT_STORE)
    assert len(roots) > 5
    assert all(windows_store.describe(der).name for der in roots[:5])


def test_the_answers_of_a_card_are_told_apart():
    # A card through CryptoTokenKit (the DNIe with OpenSC) has codes of its own.
    from app.core.store_errors import SigningCancelled, WrongPin

    kind = mac_keychain._kind_of
    assert kind(-4, "CryptoTokenKit") is SigningCancelled
    assert kind(-5, "CryptoTokenKit") is WrongPin
    assert kind(-7, "CryptoTokenKit") is StoreError
    assert kind(-128, "NSOSStatusErrorDomain") is SigningCancelled
    assert kind(-25293) is WrongPin
    assert kind(-4) is StoreError  # without its domain, -4 is not the card's
