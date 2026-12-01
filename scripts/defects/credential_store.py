"""Keeping the Azure DevOps personal access token in Windows Credential Manager.

Why here and not in a file: Azure DevOps shows a token's value exactly once, when it is made. A tool that refuses to keep
it pushes people to paste it into a text file or a note, which is worse than not asking. Credential Manager is where
Windows keeps secrets for the signed-in user: encrypted under their Windows login, readable only by them, on this
machine only (not roaming, not in OneDrive, not in the project folder). The project's config files and the
repository never see it.

Standard library only (ctypes and Windows' own advapi32), so nothing new is bundled into the exe. On anything that is
not Windows, nothing is saved and load() always answers None.
"""
import ctypes
import sys

TARGET = "ADO Test Converter/Azure DevOps personal access token"    # the name it is listed under in Credential Manager

_CRED_TYPE_GENERIC = 1
_CRED_PERSIST_LOCAL_MACHINE = 2       # this user, this computer, across sign-ins; never copied to other machines


class CredentialStoreError(Exception):
    """Windows would not save the token; the message says what it reported."""


def available():
    return sys.platform == "win32"


if available():
    from ctypes import wintypes

    class _CREDENTIAL(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
                    ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
                    ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]

    _advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    _write = _advapi.CredWriteW
    _write.argtypes, _write.restype = [ctypes.POINTER(_CREDENTIAL), wintypes.DWORD], wintypes.BOOL
    _read = _advapi.CredReadW
    _read.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(_CREDENTIAL))]
    _read.restype = wintypes.BOOL
    _delete = _advapi.CredDeleteW
    _delete.argtypes, _delete.restype = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD], wintypes.BOOL
    _free = _advapi.CredFree
    _free.argtypes, _free.restype = [ctypes.c_void_p], None


def save(token, target=TARGET):
    """Keep the token (replacing any kept before). Raises CredentialStoreError if Windows refuses."""
    token = (token or "").strip()
    if not available():
        raise CredentialStoreError("a token can only be remembered on Windows")
    if not token:
        raise CredentialStoreError("there is no token to remember")
    blob = token.encode("utf-16-le")
    buffer = ctypes.create_string_buffer(blob, len(blob))
    credential = _CREDENTIAL()
    credential.Type = _CRED_TYPE_GENERIC
    credential.TargetName = target
    credential.CredentialBlobSize = len(blob)
    credential.CredentialBlob = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))
    credential.Persist = _CRED_PERSIST_LOCAL_MACHINE
    credential.UserName = "ADO_PAT"
    if not _write(ctypes.byref(credential), 0):
        raise CredentialStoreError(f"Windows Credential Manager refused it (error {ctypes.get_last_error()})")


def load(target=TARGET):
    """The kept token, or None when there is none (or this is not Windows)."""
    if not available():
        return None
    pointer = ctypes.POINTER(_CREDENTIAL)()
    if not _read(target, _CRED_TYPE_GENERIC, 0, ctypes.byref(pointer)):
        return None
    try:
        credential = pointer.contents
        return ctypes.string_at(credential.CredentialBlob, credential.CredentialBlobSize).decode("utf-16-le") or None
    finally:
        _free(pointer)


def forget(target=TARGET):
    """Remove the kept token. True if there was one."""
    return bool(available() and _delete(target, _CRED_TYPE_GENERIC, 0))
