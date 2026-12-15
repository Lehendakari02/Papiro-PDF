"""A made-up card with a certificate, for the tests of signing with a card.

Usage (Linux, with SoftHSM installed: package ``softhsm2``):
    python packaging/card_for_tests.py FOLDER P12_FILE P12_PASSWORD PIN

Makes in FOLDER a SoftHSM card (a card that lives in files, made for tests)
holding the certificate and key of the .p12 file, protected by PIN; like the
DNIe's signing key, the card asks for the PIN again before each signature. Prints
the two values the program needs to use it, as NAME=VALUE lines:
``SOFTHSM2_CONF`` (where the card is) and ``PAPIRO_PDF_PKCS11`` (the
module that reads it, in place of OpenSC). Nothing here goes in the program.
"""

import subprocess
import sys
from pathlib import Path

MODULES = (
    "/usr/lib/softhsm/libsofthsm2.so",
    "/usr/lib/x86_64-linux-gnu/softhsm/libsofthsm2.so",
    "/usr/lib64/softhsm/libsofthsm2.so",
)
LABEL = "prueba"


def softhsm_module() -> str | None:
    return next((module for module in MODULES if Path(module).is_file()), None)


def make_card(folder: Path, p12: Path, password: str, pin: str) -> dict[str, str]:
    """The card, and the settings to reach it. Load the module only after
    ``SOFTHSM2_CONF`` is set in this process (SoftHSM reads it once)."""
    import os

    module = softhsm_module()
    if module is None:
        raise RuntimeError("SoftHSM is not installed (package softhsm2)")
    folder = Path(folder)
    (folder / "tokens").mkdir(parents=True, exist_ok=True)
    conf = folder / "softhsm2.conf"
    conf.write_text(f"directories.tokendir = {folder / 'tokens'}\nobjectstore.backend = file\n")
    settings = {"SOFTHSM2_CONF": str(conf), "PAPIRO_PDF_PKCS11": module}
    os.environ.update(settings)
    subprocess.run(
        [
            "softhsm2-util",
            "--init-token",
            "--free",
            "--label",
            LABEL,
            "--pin",
            pin,
            "--so-pin",
            pin + "0",
        ],
        check=True,
        capture_output=True,
        env={**os.environ, **settings},
    )
    _put_certificate(module, p12, password, pin)
    return settings


def _put_certificate(module: str, p12: Path, password: str, pin: str) -> None:
    import pkcs11
    from cryptography.hazmat.primitives.serialization import (
        Encoding,
        NoEncryption,
        PrivateFormat,
        pkcs12,
    )
    from pkcs11 import Attribute, CertificateType, KeyType, ObjectClass
    from pkcs11.util.rsa import decode_rsa_private_key

    key, certificate, _others = pkcs12.load_key_and_certificates(
        Path(p12).read_bytes(), password.encode()
    )
    secret = key.private_bytes(Encoding.DER, PrivateFormat.TraditionalOpenSSL, NoEncryption())
    attributes = decode_rsa_private_key(secret)
    attributes.update(
        {
            Attribute.CLASS: ObjectClass.PRIVATE_KEY,
            Attribute.KEY_TYPE: KeyType.RSA,
            Attribute.ID: b"\x01",
            Attribute.LABEL: "firma",
            Attribute.TOKEN: True,
            Attribute.PRIVATE: True,
            Attribute.SENSITIVE: True,
            Attribute.SIGN: True,
            # As the DNIe's signing key (the certificate «FIRMA») with OpenSC:
            # the card wants the PIN again before each signature.
            Attribute.ALWAYS_AUTHENTICATE: True,
        }
    )
    token = pkcs11.lib(module).get_token(token_label=LABEL)
    with token.open(rw=True, user_pin=pin) as session:
        session.create_object(attributes)
        session.create_object(
            {
                Attribute.CLASS: ObjectClass.CERTIFICATE,
                Attribute.CERTIFICATE_TYPE: CertificateType.X_509,
                Attribute.VALUE: certificate.public_bytes(Encoding.DER),
                Attribute.SUBJECT: certificate.subject.public_bytes(),
                Attribute.ID: b"\x01",
                Attribute.LABEL: "firma",
                Attribute.TOKEN: True,
            }
        )


def main() -> int:
    if len(sys.argv) != 5:
        print(__doc__)
        return 2
    folder, p12, password, pin = sys.argv[1:]
    for name, value in make_card(Path(folder), Path(p12), password, pin).items():
        print(f"{name}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
