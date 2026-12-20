"""Local NTFS protection for Owlog's private memory boundary."""

from __future__ import annotations

import ctypes as c
import msvcrt
import os
import stat
from contextlib import contextmanager
from ctypes import wintypes as w
from functools import lru_cache
from pathlib import Path

from owlog.errors import Exit, OwlogError
from owlog.platform_compat import path_is_within_or_equal, validate_absolute_root_path

_kernel = c.WinDLL("kernel32", use_last_error=True)
_security = c.WinDLL("advapi32", use_last_error=True)
_nt = c.WinDLL("ntdll")
_ptr = c.c_void_p

_READ_CONTROL = 0x00020000
_FILE_READ_ATTRIBUTES = 0x80
_FILE_SHARE_ALL = 7
_OPEN_EXISTING = 3
_OPEN_REPARSE_POINT = 0x00200000
_BACKUP_SEMANTICS = 0x02000000
_INVALID_HANDLE = _ptr(-1).value
_MISSING = {2, 3}
_DRIVE_FIXED = 3
_PERSISTENT_ACLS = 0x8
_PROTECTED_DACL = 0x1000
_FULL_CONTROL = 0x001F01FF
_ACCESS_ALLOWED_ACE = 0
_ACCESS_DENIED_ACE = 1
_INHERIT_ONLY_ACE = 0x8
_FILE_WRITE_EA = 0x00000010
_FILE_DELETE_CHILD = 0x00000040
_FILE_WRITE_ATTRIBUTES = 0x00000100
_DELETE = 0x00010000
_WRITE_DAC = 0x00040000
_WRITE_OWNER = 0x00080000
_ACCESS_SYSTEM_SECURITY = 0x01000000
_MAXIMUM_ALLOWED = 0x02000000
_GENERIC_ALL = 0x10000000
_GENERIC_WRITE = 0x40000000
_ANCESTOR_UNSAFE_MASK = (
    _FILE_WRITE_EA
    | _FILE_DELETE_CHILD
    | _FILE_WRITE_ATTRIBUTES
    | _DELETE
    | _WRITE_DAC
    | _WRITE_OWNER
    | _ACCESS_SYSTEM_SECURITY
    | _MAXIMUM_ALLOWED
    | _GENERIC_ALL
    | _GENERIC_WRITE
)
_FILE_OPEN = 1
_FILE_CREATE = 2
_FILE_DIRECTORY_FILE = 0x01
_FILE_SYNCHRONOUS_IO_NONALERT = 0x20
_SYNCHRONIZE = 0x00100000
_SYSTEM = "S-1-5-18"
_ADMINS = "S-1-5-32-544"
_OWNER_RIGHTS = "S-1-3-4"
_TRUSTED_INSTALLER = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"
_TOKEN_USER = 1
_TOKEN_OWNER = 4
_TOKEN_IMPERSONATION_LEVEL = 9
_TOKEN_DUPLICATE = 0x0002
_TOKEN_IMPERSONATE = 0x0004
_TOKEN_QUERY = 0x0008
_TOKEN_ADJUST_DEFAULT = 0x0080
_SECURITY_IMPERSONATION = 2
_DOS_PREFIX = "\\\\?\\"


class _UnicodeString(c.Structure):
    _fields_ = [("length", w.WORD), ("capacity", w.WORD), ("buffer", w.LPWSTR)]


class _ObjectAttributes(c.Structure):
    _fields_ = [("length", w.ULONG), ("root", w.HANDLE), ("name", c.POINTER(_UnicodeString)),
                ("flags", w.ULONG), ("descriptor", _ptr), ("quality_of_service", _ptr)]


class _IoStatusBlock(c.Structure):
    _fields_ = [("status_or_pointer", _ptr), ("information", c.c_size_t)]


class _FileAttributeTagInfo(c.Structure):
    _fields_ = [("attributes", w.DWORD), ("tag", w.DWORD)]


class _FileIdInfo(c.Structure):
    _fields_ = [("volume_serial", c.c_uint64), ("file_id", c.c_ubyte * 16)]


class _AclSizeInfo(c.Structure):
    _fields_ = [("count", w.DWORD), ("used", w.DWORD), ("free", w.DWORD)]


class _AllowAce(c.Structure):
    _fields_ = [("type", c.c_ubyte), ("flags", c.c_ubyte), ("size", w.WORD),
                ("mask", w.DWORD), ("sid_start", w.DWORD)]


def _bind(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.restype = result
    fn.argtypes = args
    return fn


_close = _bind(_kernel, "CloseHandle", w.BOOL, w.HANDLE)
_free = _bind(_kernel, "LocalFree", _ptr, _ptr)
_current_process = _bind(_kernel, "GetCurrentProcess", w.HANDLE)
_current_thread = _bind(_kernel, "GetCurrentThread", w.HANDLE)
_current_thread_id = _bind(_kernel, "GetCurrentThreadId", w.DWORD)
_drive_type = _bind(_kernel, "GetDriveTypeW", w.UINT, w.LPCWSTR)
_create_relative = _bind(_nt, "NtCreateFile", c.c_long, c.POINTER(w.HANDLE), w.DWORD,
                         c.POINTER(_ObjectAttributes), c.POINTER(_IoStatusBlock), _ptr, w.DWORD,
                         w.DWORD, w.DWORD, w.DWORD, _ptr, w.DWORD)
_status_to_error = _bind(_nt, "RtlNtStatusToDosError", w.ULONG, c.c_long)
_open = _bind(_kernel, "CreateFileW", w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD,
              _ptr, w.DWORD, w.DWORD, w.HANDLE)
_final_path = _bind(_kernel, "GetFinalPathNameByHandleW", w.DWORD, w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD)
_file_info = _bind(_kernel, "GetFileInformationByHandleEx", w.BOOL, w.HANDLE, c.c_int, _ptr, w.DWORD)
_volume_info = _bind(_kernel, "GetVolumeInformationByHandleW", w.BOOL, w.HANDLE, w.LPWSTR, w.DWORD,
                     _ptr, _ptr, c.POINTER(w.DWORD), w.LPWSTR, w.DWORD)
_open_token = _bind(_security, "OpenProcessToken", w.BOOL, w.HANDLE, w.DWORD, c.POINTER(w.HANDLE))
_open_thread_token = _bind(_security, "OpenThreadToken", w.BOOL, w.HANDLE, w.DWORD,
                           w.BOOL, c.POINTER(w.HANDLE))
_token_info = _bind(_security, "GetTokenInformation", w.BOOL, w.HANDLE, c.c_int, _ptr, w.DWORD,
                    c.POINTER(w.DWORD))
_duplicate_token = _bind(_security, "DuplicateTokenEx", w.BOOL, w.HANDLE, w.DWORD, _ptr,
                         c.c_int, c.c_int, c.POINTER(w.HANDLE))
_set_token_info = _bind(_security, "SetTokenInformation", w.BOOL, w.HANDLE, c.c_int, _ptr, w.DWORD)
_set_thread_token = _bind(_security, "SetThreadToken", w.BOOL, c.POINTER(w.HANDLE), w.HANDLE)
_sid_to_string = _bind(_security, "ConvertSidToStringSidW", w.BOOL, _ptr, c.POINTER(_ptr))
_parse_sddl = _bind(_security, "ConvertStringSecurityDescriptorToSecurityDescriptorW",
                    w.BOOL, w.LPCWSTR, w.DWORD, c.POINTER(_ptr), _ptr)
_get_security = _bind(_security, "GetSecurityInfo", w.DWORD, w.HANDLE, c.c_int, w.DWORD,
                      c.POINTER(_ptr), _ptr, c.POINTER(_ptr), _ptr, c.POINTER(_ptr))
_descriptor_control = _bind(_security, "GetSecurityDescriptorControl", w.BOOL,
                            _ptr, c.POINTER(w.WORD), c.POINTER(w.DWORD))
_acl_info = _bind(_security, "GetAclInformation", w.BOOL, _ptr, _ptr, w.DWORD, c.c_int)
_get_ace = _bind(_security, "GetAce", w.BOOL, _ptr, w.DWORD, c.POINTER(_ptr))


def _sid_string(sid: _ptr) -> str:
    result = _ptr()
    if not _sid_to_string(sid, c.byref(result)):
        raise c.WinError(c.get_last_error())
    try:
        return c.wstring_at(result)
    finally:
        _free(result)


@lru_cache(maxsize=1)
def current_user_sid() -> str:
    """Return TokenUser from the process token. Localized account names are irrelevant."""
    token = w.HANDLE()
    if not _open_token(_current_process(), _TOKEN_QUERY, c.byref(token)):
        raise c.WinError(c.get_last_error())
    try:
        return _token_sid(token, _TOKEN_USER)
    finally:
        _close(token)


def _token_sid_pointer(token, kind: int) -> _ptr:
    size = w.DWORD()
    if _token_info(token, kind, None, 0, c.byref(size)) or c.get_last_error() != 122:
        raise c.WinError(c.get_last_error())
    data = c.create_string_buffer(size.value)
    if not _token_info(token, kind, data, size, c.byref(size)):
        raise c.WinError(c.get_last_error())
    # Both TOKEN_USER and TOKEN_OWNER begin with a PSID pointing into data.
    return _ptr.from_buffer(data)


def _token_sid(token, kind: int) -> str:
    return _sid_string(_token_sid_pointer(token, kind))


def _restore_creation_owner(previous: w.HANDLE, thread_id: int) -> None:
    restored = False
    try:
        if _current_thread_id() == thread_id:
            restored = bool(_set_thread_token(None, previous))
    finally:
        if not restored:
            # Do not run callers, exit hooks or potentially blocking diagnostic I/O.
            os._exit(Exit.PATH)


@contextmanager
def creation_owner():
    """Use TokenUser as the default owner for this thread's storage operations."""
    previous, process, duplicate = w.HANDLE(), w.HANDLE(), w.HANDLE()
    thread_id = _current_thread_id()
    restore_required = False
    try:
        try:
            access = _TOKEN_QUERY | _TOKEN_DUPLICATE
            if _open_thread_token(_current_thread(), access | _TOKEN_IMPERSONATE, True, c.byref(previous)):
                effective = previous
                level, size = c.c_int(), w.DWORD()
                if not _token_info(effective, _TOKEN_IMPERSONATION_LEVEL, c.byref(level),
                                   c.sizeof(level), c.byref(size)):
                    raise c.WinError(c.get_last_error())
                if level.value < _SECURITY_IMPERSONATION:
                    raise OwlogError(Exit.PATH, "Windows memory storage requires an impersonation-level thread token.")
            else:
                if c.get_last_error() != 1008:  # ERROR_NO_TOKEN
                    raise c.WinError(c.get_last_error())
                if not _open_token(_current_process(), access, c.byref(process)):
                    raise c.WinError(c.get_last_error())
                effective = process
            user = _token_sid_pointer(effective, _TOKEN_USER)
            user_sid = _sid_string(user)
            if user_sid != current_user_sid():
                raise OwlogError(Exit.PATH, "Refusing Windows memory storage while impersonating a different user.")
            if _token_sid(effective, _TOKEN_OWNER) != user_sid:
                # Duplicate the effective token as an impersonation token without adding privileges.
                access = _TOKEN_QUERY | _TOKEN_IMPERSONATE | _TOKEN_ADJUST_DEFAULT
                if not _duplicate_token(effective, access, None, _SECURITY_IMPERSONATION, 2, c.byref(duplicate)):
                    raise c.WinError(c.get_last_error())
                if not _set_token_info(duplicate, _TOKEN_OWNER, c.byref(user), c.sizeof(user)):
                    raise c.WinError(c.get_last_error())
                # Arm cleanup before assignment in case Python interrupts the call.
                restore_required = True
                if not _set_thread_token(None, duplicate):
                    raise c.WinError(c.get_last_error())
        except OSError as exc:
            raise _unverified(getattr(exc, "winerror", None)) from exc
        yield
    finally:
        try:
            if restore_required:
                _restore_creation_owner(previous, thread_id)
        finally:
            for handle in (duplicate, process, previous):
                if handle:
                    _close(handle)


def _path_state(path: Path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def check_home_path(path: Path) -> None:
    """Reject reparse points before a caller can canonicalize them away."""
    problem = validate_absolute_root_path(path)
    if problem is not None:
        raise OwlogError(Exit.PATH, problem)
    if not path.is_absolute() or path == Path(path.anchor) or _drive_type(path.anchor) != _DRIVE_FIXED:
        raise OwlogError(Exit.PATH, "Windows OWLOG_HOME requires a directory on a fixed local NTFS volume.")
    for component in (path, *path.parents):
        try:
            info = _path_state(component)
        except OSError as exc:
            raise _unverified(getattr(exc, "winerror", None)) from exc
        if info is not None and info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise OwlogError(Exit.PATH, "Refusing a symlink, junction or other reparse point in the OWLOG_HOME path.")


def _unverified(code: int | None = None) -> OwlogError:
    detail = f" (Windows error {code})" if code else ""
    return OwlogError(Exit.PATH, f"Cannot verify Windows memory ACL protection{detail}. "
                      "Use a local NTFS home and have its owner review permissions.")


def _insecure(path: Path, reason: str) -> OwlogError:
    label = path.name or path.anchor.removeprefix(_DOS_PREFIX) or str(path)
    return OwlogError(Exit.PATH, f"Insecure Windows memory ACL for {label}: {reason}. "
                      "Owlog did not change permissions. Review the Windows validation guide for migration.")


def _dos_path(handle) -> str:
    buffer = c.create_unicode_buffer(512)
    length = _final_path(handle, buffer, len(buffer), 0)
    if length >= len(buffer):
        buffer = c.create_unicode_buffer(length + 1)
        length = _final_path(handle, buffer, len(buffer), 0)
    if not length or length >= len(buffer):
        raise c.WinError(c.get_last_error())
    return buffer.value


@contextmanager
def _open_acl_handle(path: Path, *, missing_ok: bool = False):
    handle = _open(str(path), _READ_CONTROL | _FILE_READ_ATTRIBUTES, _FILE_SHARE_ALL,
                   None, _OPEN_EXISTING, _OPEN_REPARSE_POINT | _BACKUP_SEMANTICS, None)
    if handle == _INVALID_HANDLE:
        code = c.get_last_error()
        if missing_ok and code in _MISSING:
            yield None
            return
        raise c.WinError(code)
    try:
        info = _FileAttributeTagInfo()
        if not _file_info(handle, 9, c.byref(info), c.sizeof(info)):  # FileAttributeTagInfo
            raise c.WinError(c.get_last_error())
        if info.attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise OwlogError(Exit.PATH, "Refusing a symlink or reparse point during Windows ACL verification.")
        yield handle, bool(info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY)
    finally:
        _close(handle)


def _file_identity(handle) -> tuple[int, bytes]:
    info = _FileIdInfo()
    if not _file_info(handle, 18, c.byref(info), c.sizeof(info)):  # FileIdInfo
        raise c.WinError(c.get_last_error())
    return info.volume_serial, bytes(info.file_id)


def _verify_alias(handle, requested: Path, resolved: Path) -> None:
    mismatch = "Windows ACL verification resolved to an unexpected path."
    # Restrict alias checks to the same local DOS drive. Do not canonicalize
    # ancestors with resolve(), which could hide an intermediate reparse point.
    drive = requested.drive.removeprefix(_DOS_PREFIX)
    if (validate_absolute_root_path(resolved) is not None
            or drive.upper() != resolved.drive.removeprefix(_DOS_PREFIX).upper()):
        raise OwlogError(Exit.PATH, mismatch)
    _require_ntfs(handle)
    identity = _file_identity(handle)
    for path in (requested, resolved):
        for component in (path, *path.parents)[::-1]:
            if component.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise OwlogError(Exit.PATH, "Refusing a symlink or reparse point during Windows ACL verification.")
        with _open_acl_handle(path) as (candidate, _):
            if _file_identity(candidate) != identity:
                raise OwlogError(Exit.PATH, mismatch)


@contextmanager
def _checked_handle(path: Path, *, missing_ok: bool):
    problem = validate_absolute_root_path(path)
    if problem is not None:
        raise OwlogError(Exit.PATH, problem)
    drive = path.drive.removeprefix(_DOS_PREFIX)
    if _drive_type(drive + "\\") != _DRIVE_FIXED:
        raise OwlogError(Exit.PATH, "Windows OWLOG_HOME requires a directory on a fixed local NTFS volume.")
    with _open_acl_handle(path, missing_ok=missing_ok) as entry:
        if entry is not None:
            handle, _ = entry
            resolved = _dos_path(handle)
            # The extended DOS prefix is representational. Compare every
            # component's case exactly before taking this fast path.
            if str(path).removeprefix(_DOS_PREFIX) != resolved.removeprefix(_DOS_PREFIX):
                _verify_alias(handle, path, Path(resolved))
        yield entry


def _require_ntfs(handle) -> None:
    name = c.create_unicode_buffer(32)
    flags = w.DWORD()
    if not _volume_info(handle, None, 0, None, None, c.byref(flags), name, len(name)):
        raise c.WinError(c.get_last_error())
    if name.value.upper() != "NTFS" or not flags.value & _PERSISTENT_ACLS:
        raise OwlogError(Exit.PATH, "Windows OWLOG_HOME requires local NTFS with persistent ACLs.")


def _read_ace_header(dacl, index: int) -> tuple[_ptr, int, int, int]:
    address = _ptr()
    if not _get_ace(dacl, index, c.byref(address)):
        raise c.WinError(c.get_last_error())
    ace_type = c.c_ubyte.from_address(address.value).value
    ace_flags = c.c_ubyte.from_address(address.value + 1).value
    ace_size = w.WORD.from_address(address.value + 2).value
    return address, ace_type, ace_flags, ace_size


def _verify_acl(handle, path: Path, *, directory: bool, protected: bool) -> None:
    owner, dacl, descriptor = _ptr(), _ptr(), _ptr()
    # SE_FILE_OBJECT, OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION.
    code = _get_security(handle, 1, 5, c.byref(owner), None, c.byref(dacl), None, c.byref(descriptor))
    if code:
        raise c.WinError(code)
    try:
        user = current_user_sid()
        if not owner or _sid_string(owner) != user:
            raise _insecure(path, "the current user is not the owner")
        if not dacl:
            raise _insecure(path, "the DACL is missing or NULL")
        control, revision = w.WORD(), w.DWORD()
        if not _descriptor_control(descriptor, c.byref(control), c.byref(revision)):
            raise c.WinError(c.get_last_error())
        if protected and not control.value & _PROTECTED_DACL:
            raise _insecure(path, "the new home did not receive a protected DACL")
        size = _AclSizeInfo()
        if not _acl_info(dacl, c.byref(size), c.sizeof(size), 2):  # AclSizeInformation
            raise c.WinError(c.get_last_error())
        full_access = set()
        for index in range(size.count):
            address, ace_type, _ace_flags, ace_size = _read_ace_header(dacl, index)
            if ace_type != _ACCESS_ALLOWED_ACE:
                raise _unverified()
            if ace_size < c.sizeof(_AllowAce):
                raise _unverified()
            ace = _AllowAce.from_address(address.value)
            sid = _sid_string(_ptr(address.value + _AllowAce.sid_start.offset))
            # OWNER RIGHTS applies only to the owner already verified above.
            if sid not in {user, _SYSTEM, _ADMINS, _OWNER_RIGHTS}:
                raise _insecure(path, "a DACL entry grants access to another principal")
            # Directories must grant and propagate full access to files and directories.
            # INHERIT_ONLY and NO_PROPAGATE_INHERIT cannot meet that requirement.
            inheritance_ok = not directory or ace.flags & 0xF == 3
            has_full = (
                ace.mask & _FULL_CONTROL == _FULL_CONTROL
                or ace.mask & _GENERIC_ALL == _GENERIC_ALL
            )
            if not ace.flags & _INHERIT_ONLY_ACE and inheritance_ok and has_full:
                full_access.add(user if sid == _OWNER_RIGHTS else sid)
        if not {user, _SYSTEM} <= full_access:
            raise _insecure(path, "owner and SYSTEM need effective full access and directory inheritance")
    finally:
        _free(descriptor)


def _verify_ancestor_acl(handle, path: Path) -> None:
    """Verify an existing ancestor directory cannot be renamed, deleted, or taken over by another user."""
    owner, dacl, descriptor = _ptr(), _ptr(), _ptr()
    # SE_FILE_OBJECT, OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION.
    code = _get_security(handle, 1, 5, c.byref(owner), None, c.byref(dacl), None, c.byref(descriptor))
    if code:
        raise c.WinError(code)
    try:
        user = current_user_sid()
        trusted_owners = {user, _SYSTEM, _ADMINS, _TRUSTED_INSTALLER}
        if not owner or _sid_string(owner) not in trusted_owners:
            raise _insecure(path, "an ancestor directory is not owned by the current user or system")
        if not dacl:
            raise _insecure(path, "an ancestor DACL is missing or NULL")
        size = _AclSizeInfo()
        if not _acl_info(dacl, c.byref(size), c.sizeof(size), 2):  # AclSizeInformation
            raise c.WinError(c.get_last_error())
        # OWNER_RIGHTS applies only to the owner already verified in trusted_owners above.
        trusted_principals = trusted_owners | {_OWNER_RIGHTS}
        for index in range(size.count):
            address, ace_type, _ace_flags, ace_size = _read_ace_header(dacl, index)
            if ace_type not in {_ACCESS_ALLOWED_ACE, _ACCESS_DENIED_ACE}:
                raise _unverified()
            if ace_size < c.sizeof(_AllowAce):
                raise _unverified()
            if ace_type == _ACCESS_DENIED_ACE:
                # Deny ACEs cannot grant access and are never credited to cancel allow ACEs.
                continue
            ace = _AllowAce.from_address(address.value)
            if ace.flags & _INHERIT_ONLY_ACE:
                # Inherit-only ACEs do not apply to this ancestor directory itself.
                continue
            sid = _sid_string(_ptr(address.value + _AllowAce.sid_start.offset))
            if sid in trusted_principals:
                continue
            if ace.mask & _ANCESTOR_UNSAFE_MASK:
                raise _insecure(path, "an ancestor directory grants destructive or control permissions to another principal")
    finally:
        _free(descriptor)


def verify_ancestors(home: Path) -> None:
    """Verify every existing ancestor of home on local NTFS is safe from cross-user replacement."""
    home = Path(os.path.abspath(home))
    try:
        for ancestor in home.parents:
            with _checked_handle(ancestor, missing_ok=True) as entry:
                if entry is None:
                    continue
                handle, directory = entry
                if not directory:
                    raise OwlogError(Exit.PATH, "A Windows memory home parent is not a directory.")
                _require_ntfs(handle)
                _verify_ancestor_acl(handle, ancestor)
    except OSError as exc:
        raise _unverified(getattr(exc, "winerror", None)) from exc


def verify_open_fd(fd: int, expected: Path, *, home: Path | None = None) -> None:
    """Verify an already-open CRT file descriptor before reading, writing, or locking.

    Borrows the Win32 HANDLE from ``fd`` via ``msvcrt.get_osfhandle``; never closes it.
    """
    expected_abs = Path(os.path.abspath(expected))
    problem = validate_absolute_root_path(expected_abs)
    if problem is not None:
        raise OwlogError(Exit.PATH, problem)
    try:
        raw_handle = msvcrt.get_osfhandle(fd)
        handle = w.HANDLE(raw_handle)
        if not raw_handle or handle.value == _INVALID_HANDLE:
            raise _unverified()
        info = _FileAttributeTagInfo()
        if not _file_info(handle, 9, c.byref(info), c.sizeof(info)):  # FileAttributeTagInfo
            raise c.WinError(c.get_last_error())
        if info.attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise OwlogError(Exit.PATH, "Refusing a symlink or reparse point during Windows ACL verification.")
        if info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY:
            raise OwlogError(Exit.PATH, "Refusing a directory where a regular file was expected.")
        _require_ntfs(handle)
        resolved = _dos_path(handle)
        if str(expected_abs).removeprefix(_DOS_PREFIX) != resolved.removeprefix(_DOS_PREFIX):
            _verify_alias(handle, expected_abs, Path(resolved))
        if home is not None:
            home_abs = Path(os.path.abspath(home))
            if not path_is_within_or_equal(expected_abs, home_abs, is_windows=True):
                raise OwlogError(Exit.PATH, "Refusing a path outside OWLOG_HOME.")
        _verify_acl(handle, expected_abs, directory=False, protected=False)
    except OSError as exc:
        raise _unverified(getattr(exc, "winerror", None)) from exc


def verify_object(path: Path, *, missing_ok: bool = False, home: bool = False, protected: bool = False) -> bool:
    """Verify effective allow entries on a handle, with no path-based ACL writes."""
    path = Path(os.path.abspath(path))
    if home:
        verify_ancestors(path)
    try:
        with _checked_handle(path, missing_ok=missing_ok) as entry:
            if entry is None:
                return False
            handle, directory = entry
            if home:
                if not directory:
                    raise OwlogError(Exit.PATH, "Memory home is not a directory.")
                _require_ntfs(handle)
            _verify_acl(handle, path, directory=directory, protected=protected)
            return directory
    except OSError as exc:
        raise _unverified(getattr(exc, "winerror", None)) from exc


def verify_tree(home: Path) -> None:
    """Check existing storage once at a command or outer writer boundary."""
    home = Path(os.path.abspath(home))
    check_home_path(home)
    if not verify_object(home, missing_ok=True, home=True):
        return
    pending = [home]
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except FileNotFoundError:
                        continue  # A concurrent writer can remove a temporary file.
                    if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        continue  # Existing consumers refuse or skip links at the point of use.
                    path = Path(entry.path)
                    if verify_object(path, missing_ok=True):
                        pending.append(path)
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise _unverified(getattr(exc, "winerror", None)) from exc


def _open_or_create_relative_dir(parent_handle, leaf: str, descriptor) -> tuple[w.HANDLE, bool]:
    """Create a child directory relative to parent_handle, or open an existing entry without mutating it."""
    name_size = len(leaf.encode("utf-16-le"))
    name = _UnicodeString(name_size, name_size + 2, leaf)
    access = _READ_CONTROL | _FILE_READ_ATTRIBUTES | _SYNCHRONIZE
    create_attrs = _ObjectAttributes(
        c.sizeof(_ObjectAttributes),
        parent_handle,
        c.pointer(name),
        0x40,  # OBJ_CASE_INSENSITIVE
        descriptor,
        None,
    )
    handle, info = w.HANDLE(), _IoStatusBlock()
    status = _create_relative(
        c.byref(handle),
        access,
        c.byref(create_attrs),
        c.byref(info),
        None,
        0,
        _FILE_SHARE_ALL,
        _FILE_CREATE,
        _OPEN_REPARSE_POINT | _FILE_DIRECTORY_FILE | _FILE_SYNCHRONOUS_IO_NONALERT,
        None,
        0,
    )
    if status >= 0:
        return handle, True
    code = _status_to_error(status)
    if code not in {80, 183}:  # Existing entries are never opened for ACL mutation.
        raise c.WinError(code)
    open_attrs = _ObjectAttributes(
        c.sizeof(_ObjectAttributes),
        parent_handle,
        c.pointer(name),
        0x40,  # OBJ_CASE_INSENSITIVE
        None,
        None,
    )
    existing, open_info = w.HANDLE(), _IoStatusBlock()
    open_status = _create_relative(
        c.byref(existing),
        access,
        c.byref(open_attrs),
        c.byref(open_info),
        None,
        0,
        _FILE_SHARE_ALL,
        _FILE_OPEN,
        _OPEN_REPARSE_POINT | _FILE_SYNCHRONOUS_IO_NONALERT,
        None,
        0,
    )
    if open_status < 0:
        raise c.WinError(_status_to_error(open_status))
    return existing, False


def _handle_is_directory(handle) -> bool:
    info = _FileAttributeTagInfo()
    if not _file_info(handle, 9, c.byref(info), c.sizeof(info)):  # FileAttributeTagInfo
        raise c.WinError(c.get_last_error())
    if info.attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OwlogError(Exit.PATH, "Refusing a symlink or reparse point during Windows ACL verification.")
    return bool(info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY)


def _make_directory(path: Path, sddl: str) -> None:
    """Create one leaf relative to a checked parent handle, with its initial DACL."""
    descriptor = _ptr()
    if not _parse_sddl(sddl, 1, c.byref(descriptor), None):
        raise c.WinError(c.get_last_error())
    try:
        name_size = len(path.name.encode("utf-16-le"))
        name = _UnicodeString(name_size, name_size + 2, path.name)
        with _checked_handle(path.parent, missing_ok=False) as (parent, directory):
            if not directory:
                raise OwlogError(Exit.PATH, "A Windows memory home parent is not a directory.")
            _require_ntfs(parent)
            attrs = _ObjectAttributes(c.sizeof(_ObjectAttributes), parent, c.pointer(name),
                                      0x40, descriptor, None)  # OBJ_CASE_INSENSITIVE
            handle, info = w.HANDLE(), _IoStatusBlock()
            status = _create_relative(
                c.byref(handle), _READ_CONTROL | _FILE_READ_ATTRIBUTES | _SYNCHRONIZE,
                c.byref(attrs), c.byref(info), None, 0, _FILE_SHARE_ALL, _FILE_CREATE,
                _OPEN_REPARSE_POINT | _FILE_DIRECTORY_FILE | _FILE_SYNCHRONOUS_IO_NONALERT, None, 0,
            )
            if status >= 0:
                _close(handle)
                return
            code = _status_to_error(status)
            if code not in {80, 183}:  # An existing object is never opened for mutation.
                raise c.WinError(code)
    finally:
        _free(descriptor)


def ensure_private_home(home: Path) -> None:
    home = Path(os.path.abspath(home))
    check_home_path(home)
    verify_ancestors(home)
    try:
        with _checked_handle(home, missing_ok=True) as entry:
            if entry is not None:
                handle, directory = entry
                if not directory:
                    raise OwlogError(Exit.PATH, "Memory home is not a directory.")
                _require_ntfs(handle)
                _verify_acl(handle, home, directory=True, protected=False)
                return
        parents = list(home.parents)
        ancestor_idx = next(idx for idx, parent in enumerate(parents) if _path_state(parent) is not None)
        ancestor = parents[ancestor_idx]
        steps = list(reversed([home, *parents[:ancestor_idx]]))
        user = current_user_sid()
        sddl = f"O:{user}D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)"
        descriptor = _ptr()
        if not _parse_sddl(sddl, 1, c.byref(descriptor), None):
            raise c.WinError(c.get_last_error())
        try:
            with _checked_handle(ancestor, missing_ok=False) as (root_handle, root_dir):
                if not root_dir:
                    raise OwlogError(Exit.PATH, "A Windows memory home parent is not a directory.")
                _require_ntfs(root_handle)
                _verify_ancestor_acl(root_handle, ancestor)
                current_handle = root_handle
                owned_handle: w.HANDLE | None = None
                try:
                    for idx, step_path in enumerate(steps):
                        is_leaf = idx == len(steps) - 1
                        child_handle, created = _open_or_create_relative_dir(current_handle, step_path.name, descriptor)
                        prev_owned = owned_handle
                        owned_handle = child_handle
                        current_handle = child_handle
                        if prev_owned is not None:
                            _close(prev_owned)
                        if not _handle_is_directory(child_handle):
                            raise OwlogError(
                                Exit.PATH,
                                "Memory home is not a directory." if is_leaf else "A Windows memory home parent is not a directory.",
                            )
                        _require_ntfs(child_handle)
                        resolved = _dos_path(child_handle)
                        if str(step_path).removeprefix(_DOS_PREFIX) != resolved.removeprefix(_DOS_PREFIX):
                            _verify_alias(child_handle, step_path, Path(resolved))
                        if is_leaf:
                            _verify_acl(child_handle, step_path, directory=True, protected=created)
                        elif created:
                            _verify_acl(child_handle, step_path, directory=True, protected=True)
                        else:
                            _verify_ancestor_acl(child_handle, step_path)
                finally:
                    if owned_handle is not None:
                        _close(owned_handle)
        finally:
            _free(descriptor)
    except OSError as exc:
        raise _unverified(getattr(exc, "winerror", None)) from exc
