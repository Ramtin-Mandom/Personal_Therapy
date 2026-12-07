"""Secrets in Windows Credential Manager, outside the app's database, exports, backups and Git.

Used for the Slack user token of the Send to Dot feature. A generic credential is stored per Windows user and
stays on this computer (CRED_PERSIST_LOCAL_MACHINE: it doesn't roam with the profile). Off Windows, or when
the Credential Manager can't be reached, `MemoryStore` keeps the value only until the app closes.
"""
import ctypes
import sys

TARGET_PREFIX = "Reflection:"


class MemoryStore:
    """Non-persistent store, for tests and as a fallback."""

    def __init__(self):
        self.values = {}

    def get(self, name):
        return self.values.get(name)

    def set(self, name, value):
        self.values[name] = value

    def delete(self, name):
        self.values.pop(name, None)


class WindowsCredentialStore:
    CRED_TYPE_GENERIC = 1
    CRED_PERSIST_LOCAL_MACHINE = 2
    ERROR_NOT_FOUND = 1168

    def __init__(self):
        from ctypes import wintypes

        class FILETIME(ctypes.Structure):
            _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

        class CREDENTIAL(ctypes.Structure):
            _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                        ("Comment", wintypes.LPWSTR), ("LastWritten", FILETIME),
                        ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
                        ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                        ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                        ("UserName", wintypes.LPWSTR)]

        self.CREDENTIAL = CREDENTIAL
        adv = ctypes.WinDLL("advapi32", use_last_error=True)
        self._write = adv.CredWriteW
        self._write.argtypes = [ctypes.POINTER(CREDENTIAL), wintypes.DWORD]
        self._write.restype = wintypes.BOOL
        self._read = adv.CredReadW
        self._read.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                               ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
        self._read.restype = wintypes.BOOL
        self._delete = adv.CredDeleteW
        self._delete.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self._delete.restype = wintypes.BOOL
        self._free = adv.CredFree
        self._free.argtypes = [ctypes.c_void_p]

    def get(self, name):
        ptr = ctypes.POINTER(self.CREDENTIAL)()
        if not self._read(TARGET_PREFIX + name, self.CRED_TYPE_GENERIC, 0, ctypes.byref(ptr)):
            if ctypes.get_last_error() == self.ERROR_NOT_FOUND:
                return None
            raise OSError(ctypes.get_last_error(), "Credential Manager couldn't be read")
        try:
            cred = ptr.contents
            return ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize).decode("utf-16-le")
        finally:
            self._free(ptr)

    def set(self, name, value):
        blob = value.encode("utf-16-le")
        buf = ctypes.create_string_buffer(blob, len(blob))
        cred = self.CREDENTIAL()
        cred.Type = self.CRED_TYPE_GENERIC
        cred.TargetName = TARGET_PREFIX + name
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))
        cred.Persist = self.CRED_PERSIST_LOCAL_MACHINE
        cred.UserName = "Reflection"
        if not self._write(ctypes.byref(cred), 0):
            raise OSError(ctypes.get_last_error(), "Credential Manager couldn't be written")

    def delete(self, name):
        if not self._delete(TARGET_PREFIX + name, self.CRED_TYPE_GENERIC, 0) and \
                ctypes.get_last_error() != self.ERROR_NOT_FOUND:
            raise OSError(ctypes.get_last_error(), "Credential Manager entry couldn't be removed")


def default_store():
    if sys.platform == "win32":
        try:
            return WindowsCredentialStore()
        except (OSError, AttributeError):
            pass
    return MemoryStore()
