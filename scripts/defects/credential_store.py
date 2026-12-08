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

TARGET = "ADO Migration Tool/Azure DevOps personal access token"    # the name it is listed under in Credential Manager
# Where earlier versions kept it (the tool was called ADO Test Converter until Dec 8, 2026). A token found there is
# moved to TARGET the first time it is read, so renaming the tool does not make anyone paste their token again.
LEGACY_TARGETS = ("ADO Test Converter/Azure DevOps personal access token",)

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


def _legacy(target, legacy):
    """The older names to look under: LEGACY_TARGETS for the tool's own entry, none for any other name."""
    if legacy is not None:
        return tuple(legacy)
    return LEGACY_TARGETS if target == TARGET else ()


def _load_one(target):
    pointer = ctypes.POINTER(_CREDENTIAL)()
    if not _read(target, _CRED_TYPE_GENERIC, 0, ctypes.byref(pointer)):
        return None
    try:
        credential = pointer.contents
        return ctypes.string_at(credential.CredentialBlob, credential.CredentialBlobSize).decode("utf-16-le") or None
    finally:
        _free(pointer)


def load(target=TARGET, legacy=None):
    """The kept token, or None when there is none (or this is not Windows).

    If there is none under target but there is one under an older name, it is moved to target (and the old entry
    removed) so the next read finds it in the right place. If Windows refuses the move, the old one is still used."""
    if not available():
        return None
    token = _load_one(target)
    if token:
        return token
    for old in _legacy(target, legacy):
        token = _load_one(old)
        if token:
            try:
                save(token, target)
                _delete(old, _CRED_TYPE_GENERIC, 0)
            except CredentialStoreError:
                pass
            return token
    return None


def forget(target=TARGET, legacy=None):
    """Remove the kept token, under its current name and any older one. True if there was one."""
    if not available():
        return False
    removed = [bool(_delete(name, _CRED_TYPE_GENERIC, 0)) for name in (target,) + _legacy(target, legacy)]
    return any(removed)
