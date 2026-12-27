"""What the window needs to know about signing without loading what signs.

pyHanko and what it brings (a third of the time the program takes to open) are
loaded by ``app.core.signing``, only when something is going to be signed.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyhanko.sign.signers import Signer

# A free timestamping service, trusted by Adobe Reader. It can be changed in the
# settings (for example to a qualified Spanish one).
DEFAULT_TIMESTAMP_SERVER = "http://timestamp.digicert.com"
BOX_SIZE = (170.0, 56.0)  # a visible signature, as shown: 6 by 2 centimetres


class SigningError(Exception):
    """The document could not be signed. The original file is untouched."""


class CertificateExpired(SigningError):
    """The certificate is out of date (or not valid yet): validators refuse it."""


class NotForSigning(SigningError):
    """The certificate is meant for other uses (encrypting, logging in)."""


class PasswordProtected(SigningError):
    """The document asks for a password, and none (or a wrong one) was given."""


class NotAllowed(SigningError):
    """The author of the document does not allow filling it in or signing it."""


class AlreadySigned(SigningError):
    """The document has a signature: only the first one can close it."""


class DocumentClosed(SigningError):
    """A signature of the document allows no change, not even another signature."""


class TimestampFailed(SigningError):
    """The timestamping server could not be reached or gave a bad answer."""


@dataclass(frozen=True)
class Visible:
    """Where a visible signature goes and what it shows.

    ``rect`` is in the coordinates of the page as shown (turned pages too),
    like everything the view hands over. ``png`` is the handwritten signature
    to show at its left, if wanted. ``field``: the name of an empty signature
    field of the document to sign in (``rect`` is then its box).
    """

    page: int
    rect: tuple[float, float, float, float]
    png: bytes | None = None
    field: str = ""


# The same functions as in ``signing``, which is loaded when one is used.


def empty_signature_fields(path: str | Path, password: str | None = None) -> list[tuple]:
    from app.core import signing

    return signing.empty_signature_fields(path, password)


def load_p12_signer(path: str | Path, password: str) -> Signer:
    from app.core import signing

    return signing.load_p12_signer(path, password)


def store_signer(certificate, window_handle: int | None = None) -> Signer:
    from app.core import signing

    return signing.WindowsStoreSigner(certificate, window_handle=window_handle)


def is_store_signer(signer: Signer) -> bool:
    from app.core import signing

    return isinstance(signer, signing.WindowsStoreSigner)


def key_kept_open(signer: Signer):
    from app.core import signing

    return signing.key_kept_open(signer)


def sign_pdf(*args, **more) -> Path:
    from app.core import signing

    return signing.sign_pdf(*args, **more)
