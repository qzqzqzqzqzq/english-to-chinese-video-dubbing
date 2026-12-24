"""Protect local credentials in the current Windows user account."""

import ctypes as ct


class CredentialError(Exception):
    pass


class Blob(ct.Structure):
    _fields_ = [("size", ct.c_uint32), ("data", ct.c_void_p)]


def protect(data, decode=False):
    buf = ct.create_string_buffer(data)
    src = Blob(len(data), ct.addressof(buf))
    dst = Blob()
    fn = ct.windll.crypt32.CryptUnprotectData if decode else ct.windll.crypt32.CryptProtectData
    if not fn(ct.byref(src), None, None, None, None, 1, ct.byref(dst)):
        raise CredentialError("Windows 无法读写密钥。")
    try:
        return ct.string_at(dst.data, dst.size)
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(dst.data))
