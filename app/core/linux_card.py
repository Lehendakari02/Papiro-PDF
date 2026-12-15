"""Bridge to identity cards and certificate cards on Linux (DNIe and others).

On Windows the card is reached through the Windows store and on the Mac
through the Keychain; Linux has no store of its own. There, cards are read
with a PKCS#11 module: a library that knows the card and that every program
can load. OpenSC (package ``opensc``) is the usual one and reads the DNIe;
the Spanish police also offer their own (``libpkcs11-dnie.so``). This module
loads the first one installed with ``python-pkcs11`` (MIT, decided by Julen
on 08/12/2026) and offers the same functions as ``mac_keychain``, so the
rest of the program signs the same way on the three systems.

Linux does not show a PIN window for the card: the program asks for the PIN
itself (``ask_pin``, which the window sets) when the key is opened, and keeps
the card open while the key is held, so several documents ask once. The PIN
only goes to the card; it is never kept.

The signing key of the DNIe (the certificate «FIRMA») asks for the PIN again
before each signature: OpenSC marks it ``CKA_ALWAYS_AUTHENTICATE``. For that
key the PIN typed when the key was opened goes to the card again with each
signature, so a batch still asks once; it is forgotten when the key is closed.

Everything here works only on Linux with a module installed. Elsewhere
``is_available()`` is False.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from asn1crypto import algos, x509

from app.core.store_errors import CardBlocked, NoCard, SigningCancelled, StoreError, WrongPin

MODULE_SETTING = "PAPIRO_PDF_PKCS11"  # another module (the tests use SoftHSM)
# The modules tried, the usual places of each distribution.
MODULES = (
    "/usr/lib/x86_64-linux-gnu/opensc-pkcs11.so",
    "/usr/lib/aarch64-linux-gnu/opensc-pkcs11.so",
    "/usr/lib64/opensc-pkcs11.so",
    "/usr/lib/opensc-pkcs11.so",
    "/usr/lib/x86_64-linux-gnu/pkcs11/opensc-pkcs11.so",
    "/usr/lib64/pkcs11/opensc-pkcs11.so",
    "/usr/lib/pkcs11/opensc-pkcs11.so",
    "/usr/lib/libpkcs11-dnie.so",
    "/usr/lib64/libpkcs11-dnie.so",
)

# Asked when a key is opened: (the certificate's name, last try?) -> the PIN,
# or None when the person cancels. Set by the window; without it no PIN.
ask_pin: Callable[[str, bool], str | None] | None = None

_lock = threading.Lock()
_library = None
_tried = False

# The start of the DigestInfo (PKCS#1 v1.5) of each digest: RSA cards sign
# the DigestInfo, not the bare digest.
_DIGEST_INFO = {
    "sha1": bytes.fromhex("3021300906052b0e03021a05000414"),
    "sha256": bytes.fromhex("3031300d060960864801650304020105000420"),
    "sha384": bytes.fromhex("3041300d060960864801650304020205000430"),
    "sha512": bytes.fromhex("3051300d060960864801650304020305000440"),
}


def module_path() -> str | None:
    """The PKCS#11 module to use, or None when there is none."""
    chosen = os.environ.get(MODULE_SETTING)
    if chosen:
        return chosen if Path(chosen).is_file() else None
    if not sys.platform.startswith("linux"):
        return None
    return next((path for path in MODULES if Path(path).is_file()), None)


def _the_library():
    """The module, loaded once (PKCS#11 is started once for the program)."""
    global _library, _tried
    if _tried:
        return _library
    _tried = True
    path = module_path()
    if path is None:
        return None
    try:
        import pkcs11

        _library = pkcs11.lib(path)
    except Exception:  # noqa: BLE001 - a broken module is no module
        _library = None
    return _library


def is_available() -> bool:
    return _the_library() is not None


def _tokens():
    library = _the_library()
    if library is None:
        raise StoreError("No PKCS#11 module (install OpenSC to use a card)")
    found = []
    for slot in library.get_slots(token_present=True):
        try:
            found.append(slot.get_token())
        except Exception:  # noqa: BLE001, S112 - a reader that fails hides no other
            continue
    return found


def _certificates_of(session) -> list[tuple[bytes, bytes]]:
    """(DER, CKA_ID) of the certificates of a card."""
    from pkcs11 import Attribute, ObjectClass

    found = []
    for item in session.get_objects({Attribute.CLASS: ObjectClass.CERTIFICATE}):
        try:
            der = bytes(item[Attribute.VALUE])
        except Exception:  # noqa: BLE001, S112
            continue
        try:
            key_id = bytes(item[Attribute.ID])
        except Exception:  # noqa: BLE001
            key_id = b""
        found.append((der, key_id))
    return found


def _is_authority(der: bytes) -> bool:
    try:
        return bool(x509.Certificate.load(der).ca)
    except Exception:  # noqa: BLE001
        return True


def store_certificates(store_name: str, only_with_private_key: bool = False) -> list[bytes]:
    """The certificates of the cards in the readers. For the personal store,
    the people's ones (their keys are only seen after the PIN, so every
    certificate that is not an authority's counts); for the others, the
    authorities' ones the cards bring."""
    personal = store_name == "MY"
    found: list[bytes] = []
    with _lock:
        for token in _tokens():
            try:
                with token.open() as session:
                    for der, _key_id in _certificates_of(session):
                        if _is_authority(der) != personal and der not in found:
                            found.append(der)
            except Exception:  # noqa: BLE001, S112 - a card being taken out
                continue
    return found


def _thumbprint(der: bytes) -> str:
    return hashlib.sha1(der, usedforsecurity=False).hexdigest()


def _name_of(der: bytes) -> str:
    try:
        fields = x509.Certificate.load(der).subject.native
    except Exception:  # noqa: BLE001
        return ""
    name = fields.get("common_name", "")
    return name if isinstance(name, str) else ", ".join(name)


def _fail(error: Exception) -> None:
    """The errors of the card, as the program's."""
    from pkcs11 import exceptions as problems

    if isinstance(error, (problems.PinIncorrect, problems.PinInvalid, problems.PinLenRange)):
        raise WrongPin(f"Wrong PIN ({type(error).__name__})") from error
    if isinstance(error, problems.PinLocked):
        raise CardBlocked("The card is locked: too many wrong PINs") from error
    if isinstance(error, (problems.TokenNotPresent, problems.DeviceRemoved, problems.NoSuchToken)):
        raise NoCard("The card is not in the reader") from error
    if isinstance(error, (problems.FunctionCancelled, problems.FunctionRejected)):
        # Rejected: the person said no in the card's own confirmation window
        # (OpenSC asks it before each signature with the DNIe's signing key).
        raise SigningCancelled() from error
    raise StoreError(f"The card refused to sign ({type(error).__name__}: {error})") from error


def _asks_each_time(key) -> bool:
    """Whether the card wants the PIN again before each signature with ``key``
    (``CKA_ALWAYS_AUTHENTICATE``, as the DNIe's signing key)."""
    from pkcs11 import Attribute

    try:
        return bool(key[Attribute.ALWAYS_AUTHENTICATE])
    except Exception:  # noqa: BLE001 - a card that does not say: it does not ask
        return False


class OpenKey:
    """The private key of a certificate of a card, held while signing.

    Opening it asks for the PIN (``ask_pin``) and logs in to the card; the
    card stays open until ``close``: several documents, one PIN.
    ``window_handle`` is not used (the window asks, not Linux).
    """

    def __init__(self, thumbprint: str, window_handle: int | None = None) -> None:
        from pkcs11 import Attribute, ObjectClass
        from pkcs11 import exceptions as problems

        self._session = None
        self._key = None
        self._pin_each_time: str | None = None  # for a key that asks before each signature
        wanted = thumbprint.lower()
        found = None
        with _lock:
            for token in _tokens():
                try:
                    with token.open() as session:
                        matches = [
                            (der, key_id)
                            for der, key_id in _certificates_of(session)
                            if _thumbprint(der) == wanted
                        ]
                except Exception:  # noqa: BLE001, S112
                    continue
                if matches:
                    found = (token, *matches[0])
                    break
        if found is None:
            raise NoCard("The certificate is no longer in the reader")
        token, der, key_id = found
        pin = self._pin(der, token)  # not while holding the lock: a window waits
        with _lock:
            try:
                self._session = token.open(user_pin=pin)
                template = {Attribute.CLASS: ObjectClass.PRIVATE_KEY}
                if key_id:
                    template[Attribute.ID] = key_id
                keys = list(self._session.get_objects(template))
            except problems.PKCS11Error as error:
                self.close()
                _fail(error)
        if not keys:
            self.close()
            raise StoreError("The card has no private key for this certificate")
        self._key = keys[0]
        if _asks_each_time(self._key):
            self._pin_each_time = pin

    @staticmethod
    def _pin(der: bytes, token) -> str:
        asking = ask_pin
        if asking is None:
            raise SigningCancelled()
        last_try = False
        try:
            from pkcs11 import TokenFlag

            last_try = bool(token.flags & TokenFlag.USER_PIN_FINAL_TRY)
        except Exception:  # noqa: BLE001
            pass
        pin = asking(_name_of(der) or token.label, last_try)
        if not pin:
            raise SigningCancelled()
        return pin

    def __enter__(self) -> OpenKey:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def sign(self, digest: bytes, digest_algorithm: str, key_algorithm: str) -> bytes:
        from pkcs11 import Mechanism
        from pkcs11 import exceptions as problems

        if self._key is None:
            raise StoreError("The key is closed")
        try:
            if key_algorithm == "rsa":
                prefix = _DIGEST_INFO.get(digest_algorithm)
                if prefix is None:
                    raise StoreError(f"Digest {digest_algorithm!r} is not supported")
                return bytes(
                    self._key.sign(
                        prefix + digest, mechanism=Mechanism.RSA_PKCS, pin=self._pin_each_time
                    )
                )
            if key_algorithm == "ec":
                raw = bytes(
                    self._key.sign(digest, mechanism=Mechanism.ECDSA, pin=self._pin_each_time)
                )
                return algos.DSASignature.from_p1363(raw).dump()
        except problems.PKCS11Error as error:
            _fail(error)
        raise StoreError(f"Keys of type {key_algorithm!r} are not supported")

    def close(self) -> None:
        if self._session is not None:
            with contextlib.suppress(Exception):  # the card may be out already
                self._session.close()
            self._session = None
            self._key = None
        self._pin_each_time = None
