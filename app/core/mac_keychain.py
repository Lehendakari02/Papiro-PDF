"""Bridge to the Keychain of the Mac (task 7.4), as ``windows_store`` is to Windows.

A certificate installed in the Mac (for example the FNMT one, added to the
Keychain by opening its ``.p12`` file) keeps its private key inside the
Keychain: the Mac only agrees to sign with it. A DNIe or another card whose
driver the Mac has also shows up here while it is in its reader. This module
asks the Mac, through its own Security functions (no new dependency), to list
the certificates and to sign a digest. If the key is protected, the Mac itself
asks for permission, the Keychain password or the PIN; this program never
sees them.

``windows_store`` uses this module on a Mac, so the rest of the program signs
the same way on both systems.
"""

import contextlib
import ctypes
import hashlib
import sys
import threading

from app.core.store_errors import (
    NoCard,
    SigningCancelled,
    StoreError,
    WrongPin,
)

PERSONAL_STORE = "MY"
INTERMEDIATE_STORE = "CA"
ROOT_STORE = "ROOT"

# Answers of the Mac (OSStatus, also the codes of its CFError).
_CANCELLED = {-128}  # errSecUserCanceled
_WRONG_PIN = {-25293}  # errSecAuthFailed
_NOT_FOUND = -25300  # errSecItemNotFound
# A card read through CryptoTokenKit (the DNIe with OpenSC) answers with its
# own codes (TKErrorCode), in the domain «CryptoTokenKit».
_TOKEN_DOMAIN = "CryptoTokenKit"
_TOKEN_CANCELLED = {-4}  # TKErrorCodeCanceledByUser
_TOKEN_WRONG_PIN = {-5}  # TKErrorCodeAuthenticationFailed
_UTF8 = 0x08000100

_DIGEST_ALGORITHMS = {
    ("rsa", "sha1"): "kSecKeyAlgorithmRSASignatureDigestPKCS1v15SHA1",
    ("rsa", "sha256"): "kSecKeyAlgorithmRSASignatureDigestPKCS1v15SHA256",
    ("rsa", "sha384"): "kSecKeyAlgorithmRSASignatureDigestPKCS1v15SHA384",
    ("rsa", "sha512"): "kSecKeyAlgorithmRSASignatureDigestPKCS1v15SHA512",
    # X9.62: the two numbers already as DER, which is what PDF needs.
    ("ec", "sha1"): "kSecKeyAlgorithmECDSASignatureDigestX962SHA1",
    ("ec", "sha256"): "kSecKeyAlgorithmECDSASignatureDigestX962SHA256",
    ("ec", "sha384"): "kSecKeyAlgorithmECDSASignatureDigestX962SHA384",
    ("ec", "sha512"): "kSecKeyAlgorithmECDSASignatureDigestX962SHA512",
}

_lock = threading.Lock()


class _Mac:
    """The functions and names of the Mac, loaded once."""

    def __init__(self) -> None:
        cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        sec = ctypes.CDLL("/System/Library/Frameworks/Security.framework/Security")
        self.cf, self.sec = cf, sec
        p, i, n = ctypes.c_void_p, ctypes.c_int32, ctypes.c_long
        for library, name, result, arguments in (
            (cf, "CFRelease", None, [p]),
            (cf, "CFRetain", p, [p]),
            (cf, "CFArrayGetCount", n, [p]),
            (cf, "CFArrayGetValueAtIndex", p, [p, n]),
            (cf, "CFDataCreate", p, [p, ctypes.c_char_p, n]),
            (cf, "CFDataGetLength", n, [p]),
            (cf, "CFDataGetBytePtr", p, [p]),
            (cf, "CFDictionaryCreate", p, [p, p, p, n, p, p]),
            (cf, "CFErrorGetCode", n, [p]),
            (cf, "CFErrorGetDomain", p, [p]),
            (cf, "CFStringGetCString", ctypes.c_bool, [p, ctypes.c_char_p, n, ctypes.c_uint32]),
            (sec, "SecItemCopyMatching", i, [p, ctypes.POINTER(p)]),
            (sec, "SecIdentityCopyCertificate", i, [p, ctypes.POINTER(p)]),
            (sec, "SecIdentityCopyPrivateKey", i, [p, ctypes.POINTER(p)]),
            (sec, "SecCertificateCopyData", p, [p]),
            (sec, "SecKeyCreateSignature", p, [p, p, p, ctypes.POINTER(p)]),
            (sec, "SecTrustCopyAnchorCertificates", i, [ctypes.POINTER(p)]),
        ):
            function = getattr(library, name)
            function.restype = result
            function.argtypes = arguments
        self.true = p.in_dll(cf, "kCFBooleanTrue").value
        self.key_callbacks = ctypes.addressof(
            ctypes.c_char.in_dll(cf, "kCFTypeDictionaryKeyCallBacks")
        )
        self.value_callbacks = ctypes.addressof(
            ctypes.c_char.in_dll(cf, "kCFTypeDictionaryValueCallBacks")
        )

    def constant(self, name: str) -> int:
        return ctypes.c_void_p.in_dll(self.sec, name).value

    def dictionary(self, pairs: dict[str, int]) -> int:
        keys = (ctypes.c_void_p * len(pairs))(*(self.constant(k) for k in pairs))
        values = (ctypes.c_void_p * len(pairs))(*pairs.values())
        return self.cf.CFDictionaryCreate(
            None, keys, values, len(pairs), self.key_callbacks, self.value_callbacks
        )

    def data(self, raw: bytes) -> int:
        return self.cf.CFDataCreate(None, raw, len(raw))

    def text_of(self, string: int | None) -> str:
        if not string:
            return ""
        buffer = ctypes.create_string_buffer(256)
        if not self.cf.CFStringGetCString(string, buffer, len(buffer), _UTF8):
            return ""
        return buffer.value.decode("utf-8", "replace")

    def bytes_of(self, data: int) -> bytes:
        return ctypes.string_at(self.cf.CFDataGetBytePtr(data), self.cf.CFDataGetLength(data))

    def items(self, query: dict[str, int]) -> list[int]:
        """Each item found (retained: release them), or none."""
        found = ctypes.c_void_p()
        dictionary = self.dictionary(query)
        try:
            status = self.sec.SecItemCopyMatching(dictionary, ctypes.byref(found))
        finally:
            self.cf.CFRelease(dictionary)
        if status == _NOT_FOUND or not found.value:
            return []
        if status != 0:
            raise StoreError(f"The Keychain could not be read ({status})")
        return self._array(found.value)

    def _array(self, array: int) -> list[int]:
        try:
            count = self.cf.CFArrayGetCount(array)
            items = [self.cf.CFArrayGetValueAtIndex(array, n) for n in range(count)]
            for item in items:
                self.cf.CFRetain(item)  # kept after the list is let go
            return items
        finally:
            self.cf.CFRelease(array)

    def identities(self) -> list[int]:
        """The certificates with a private key: of the Keychain and of cards."""
        query = {
            "kSecClass": self.constant("kSecClassIdentity"),
            "kSecMatchLimit": self.constant("kSecMatchLimitAll"),
            "kSecReturnRef": self.true,
        }
        found = self.items(query)
        # The cards (DNIe…), which the Mac lists apart.
        with contextlib.suppress(StoreError, ValueError):
            found += self.items(
                {**query, "kSecAttrAccessGroup": self.constant("kSecAttrAccessGroupToken")}
            )
        return found

    def certificate_of(self, identity: int) -> bytes:
        certificate = ctypes.c_void_p()
        status = self.sec.SecIdentityCopyCertificate(identity, ctypes.byref(certificate))
        if status != 0:
            raise StoreError(f"The Keychain did not give the certificate ({status})")
        try:
            return self.der_of(certificate.value)
        finally:
            self.cf.CFRelease(certificate.value)

    def der_of(self, certificate: int) -> bytes:
        data = self.sec.SecCertificateCopyData(certificate)
        try:
            return self.bytes_of(data)
        finally:
            self.cf.CFRelease(data)

    def release(self, items: list[int]) -> None:
        for item in items:
            self.cf.CFRelease(item)


_mac: _Mac | None = None


def _the_mac() -> _Mac:
    global _mac
    if sys.platform != "darwin":
        raise StoreError("The Keychain is only on a Mac")
    if _mac is None:
        try:
            _mac = _Mac()
        except (OSError, ValueError, AttributeError) as error:
            raise StoreError(f"The Keychain cannot be used: {error}") from error
    return _mac


def is_available() -> bool:
    try:
        _the_mac()
    except StoreError:
        return False
    return True


def store_certificates(store_name: str, only_with_private_key: bool = False) -> list[bytes]:
    """The certificates (DER) of a "store", named as in Windows: ``MY`` the
    personal ones (with their key), ``CA`` every other certificate of the
    Keychain, ``ROOT`` the authorities the Mac trusts."""
    with _lock:
        mac = _the_mac()
        if store_name == PERSONAL_STORE:
            identities = mac.identities()
            try:
                return _unique(mac.certificate_of(identity) for identity in identities)
            finally:
                mac.release(identities)
        if store_name == ROOT_STORE:
            anchors = ctypes.c_void_p()
            if mac.sec.SecTrustCopyAnchorCertificates(ctypes.byref(anchors)) != 0:
                return []
            certificates = mac._array(anchors.value)
        else:
            certificates = mac.items(
                {
                    "kSecClass": mac.constant("kSecClassCertificate"),
                    "kSecMatchLimit": mac.constant("kSecMatchLimitAll"),
                    "kSecReturnRef": mac.true,
                }
            )
        try:
            return _unique(mac.der_of(certificate) for certificate in certificates)
        finally:
            mac.release(certificates)


def _unique(ders) -> list[bytes]:
    return list(dict.fromkeys(ders))


def _thumbprint(der: bytes) -> str:
    return hashlib.sha1(der, usedforsecurity=False).hexdigest()


class OpenKey:
    """The private key of a certificate of the Keychain, held while signing.

    The Mac asks for permission (or the PIN of a card) the first time, and
    remembers it while the key is held: several documents, one question.
    ``window_handle`` is not used: the Mac shows its own window.
    """

    def __init__(self, thumbprint: str, window_handle: int | None = None) -> None:
        self._mac = _the_mac()
        self._key = None
        with _lock:
            identities = self._mac.identities()
            try:
                for identity in identities:
                    if _thumbprint(self._mac.certificate_of(identity)) == thumbprint.lower():
                        key = ctypes.c_void_p()
                        status = self._mac.sec.SecIdentityCopyPrivateKey(
                            identity, ctypes.byref(key)
                        )
                        if status != 0:
                            _fail("The Mac could not get the private key", status)
                        self._key = key.value
                        break
            finally:
                self._mac.release(identities)
        if self._key is None:
            raise NoCard("The certificate is no longer in the Keychain or in the reader")

    def __enter__(self) -> "OpenKey":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def sign(self, digest: bytes, digest_algorithm: str, key_algorithm: str) -> bytes:
        name = _DIGEST_ALGORITHMS.get((key_algorithm, digest_algorithm))
        if name is None:
            raise StoreError(f"Cannot sign {digest_algorithm} with a {key_algorithm} key")
        if self._key is None:
            raise StoreError("The key is closed")
        mac = self._mac
        data = mac.data(digest)
        error = ctypes.c_void_p()
        try:
            signature = mac.sec.SecKeyCreateSignature(
                self._key, mac.constant(name), data, ctypes.byref(error)
            )
        finally:
            mac.cf.CFRelease(data)
        if not signature:
            code, domain = 0, ""
            if error.value:
                code = mac.cf.CFErrorGetCode(error.value)
                with contextlib.suppress(Exception):  # only to tell the errors apart
                    domain = mac.text_of(mac.cf.CFErrorGetDomain(error.value))
                mac.cf.CFRelease(error.value)
            _fail("The Mac refused to sign", code, domain)
        try:
            result = mac.bytes_of(signature)
        finally:
            mac.cf.CFRelease(signature)
        return result  # for EC already DER (X9.62), as PDF wants

    def close(self) -> None:
        if self._key is not None:
            self._mac.cf.CFRelease(self._key)
            self._key = None


def _kind_of(code: int, domain: str = "") -> type[StoreError]:
    """The program's error for an answer of the Mac (``domain`` of a CFError)."""
    if domain == _TOKEN_DOMAIN:
        if code in _TOKEN_CANCELLED:
            return SigningCancelled
        if code in _TOKEN_WRONG_PIN:
            return WrongPin
        return StoreError
    if code in _CANCELLED:
        return SigningCancelled
    if code in _WRONG_PIN:
        return WrongPin
    return StoreError


def _fail(what: str, code: int, domain: str = "") -> None:
    raise _kind_of(code, domain)(f"{what} ({domain or 'OSStatus'} {code})")
