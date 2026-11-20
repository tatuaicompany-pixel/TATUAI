"""Cofre local da chave Groq, protegido pela DPAPI do Windows (escopo do usuário atual).

O arquivo `<runtime home>/secrets/groq_api_key.dpapi` guarda a chave cifrada com `CryptProtectData`: só a mesma
conta de usuário do Windows consegue decifrá-la. A chave nunca é gravada em texto puro, nunca é distribuída
dentro do executável e nunca é registrada em log. A variável de ambiente GROQ_API_KEY tem precedência.
"""

from __future__ import annotations

import base64
import os
import sys
from pathlib import Path

from ...paths import default_runtime_home

FILE_HEADER = "lens-next-dpapi/1"
_ENTROPY = b"tatuai-lens-next/groq-api-key/1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x1


class SecretStoreError(RuntimeError):
    pass


def default_secret_path() -> Path:
    return default_runtime_home() / "secrets" / "groq_api_key.dpapi"


def dpapi_available() -> bool:
    return sys.platform == "win32"


def _crypt(data: bytes, *, protect: bool) -> bytes:
    if not dpapi_available():
        raise SecretStoreError("O cofre local protegido (DPAPI) só está disponível no Windows.")
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):  # noqa: N801 - nome da estrutura Win32
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    def blob(raw: bytes) -> tuple[DATA_BLOB, ctypes.Array]:
        buffer = ctypes.create_string_buffer(raw, len(raw))
        return DATA_BLOB(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    data_in, _keep_in = blob(data)
    entropy, _keep_entropy = blob(_ENTROPY)
    data_out = DATA_BLOB()
    if protect:
        ok = crypt32.CryptProtectData(ctypes.byref(data_in), "TATUAI LENS Groq", ctypes.byref(entropy), None, None,
                                      _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(data_out))
    else:
        ok = crypt32.CryptUnprotectData(ctypes.byref(data_in), None, ctypes.byref(entropy), None, None,
                                        _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(data_out))
    if not ok:
        raise SecretStoreError("Falha da DPAPI ao " + ("proteger" if protect else "ler") +
                               f" a chave (erro do Windows {ctypes.get_last_error()}).")
    try:
        return ctypes.string_at(data_out.pbData, data_out.cbData)
    finally:
        kernel32.LocalFree(data_out.pbData)


def validate_api_key(key: str) -> str:
    key = (key or "").strip()
    if not key:
        raise SecretStoreError("A chave está vazia.")
    if len(key) < 20 or len(key) > 300:
        raise SecretStoreError("A chave não parece válida (tamanho inesperado).")
    if any(ch.isspace() or not (32 < ord(ch) < 127) for ch in key):
        raise SecretStoreError("A chave contém caracteres inválidos.")
    return key


def save_api_key(key: str, path: Path | None = None) -> Path:
    key = validate_api_key(key)
    target = path or default_secret_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = FILE_HEADER + "\n" + base64.b64encode(_crypt(key.encode("utf-8"), protect=True)).decode("ascii") + "\n"
    temp = target.with_suffix(".tmp")
    temp.write_text(payload, encoding="ascii")
    os.replace(temp, target)
    return target


def load_api_key(path: Path | None = None) -> str | None:
    """Chave decifrada ou None (arquivo ausente, outro usuário, outro sistema ou arquivo corrompido)."""

    target = path or default_secret_path()
    try:
        if not target.is_file() or not dpapi_available():
            return None
        header, encoded = target.read_text(encoding="ascii").strip().split("\n", 1)
        if header.strip() != FILE_HEADER:
            return None
        return _crypt(base64.b64decode(encoded.strip()), protect=False).decode("utf-8") or None
    except (OSError, ValueError, SecretStoreError, UnicodeDecodeError):
        return None


def delete_api_key(path: Path | None = None) -> bool:
    target = path or default_secret_path()
    try:
        target.unlink()
        return True
    except FileNotFoundError:
        return False


__all__ = ["SecretStoreError", "default_secret_path", "delete_api_key", "dpapi_available", "load_api_key",
           "save_api_key", "validate_api_key"]
