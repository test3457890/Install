"""Check release signatures with the standard library: RSA PKCS #1 v1.5 with SHA-256.

This is the same check as `openssl dgst -sha256 -verify`. It handles only public data. Instead of parsing
the signed block, it builds the single valid block and compares all of it, so padding tricks cannot pass.
The tests run the same good and altered files through OpenSSL and through this module.
"""

import base64
import binascii
import hashlib
import hmac

RSA_ALGORITHM = bytes.fromhex("300d06092a864886f70d0101010500")
SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def _field(tag, body):
    size = len(body)
    length = bytes([size]) if size < 128 else (
        bytes([0x80 | (size.bit_length() + 7) // 8]) + size.to_bytes((size.bit_length() + 7) // 8, "big"))
    return bytes([tag]) + length + body


def _integer(value):
    return _field(2, value.to_bytes(value.bit_length() // 8 + 1, "big"))


def _encode_key(modulus, exponent):
    numbers = _field(0x30, _integer(modulus) + _integer(exponent))
    return _field(0x30, RSA_ALGORITHM + _field(3, b"\0" + numbers))


def read_public_key(pem):
    """Return the modulus of an RSA public key with 3072 to 8192 bits and exponent 65537."""
    lines = pem.decode("ascii").splitlines()
    if len(lines) < 3 or lines[0] != "-----BEGIN PUBLIC KEY-----" or lines[-1] != "-----END PUBLIC KEY-----":
        raise ValueError("The release key is not a PEM public key.")
    try:
        data = base64.b64decode("".join(lines[1:-1]), validate=True)
    except binascii.Error as exc:
        raise ValueError("The release key is damaged.") from exc
    # With a fixed exponent, the encoding is known apart from the modulus. Try each allowed key size and
    # accept only the exact standard encoding.
    ending = _integer(65537)
    for size in range(384, 1025):
        if data.endswith(ending) and len(data) > size + len(ending):
            modulus = int.from_bytes(data[-len(ending) - size:-len(ending)], "big")
            if (modulus.bit_length() + 7) // 8 == size and modulus % 2 and _encode_key(modulus, 65537) == data:
                return modulus
    raise ValueError("The release key must be RSA with 3072 to 8192 bits.")


def signature_is_valid(pem, signature, message):
    modulus = read_public_key(pem)
    size = (modulus.bit_length() + 7) // 8
    value = int.from_bytes(signature, "big")
    if len(signature) != size or value >= modulus:
        return False
    block = SHA256_PREFIX + hashlib.sha256(message).digest()
    expected = b"\0\1" + b"\xff" * (size - len(block) - 3) + b"\0" + block
    return hmac.compare_digest(pow(value, 65537, modulus).to_bytes(size, "big"), expected)
