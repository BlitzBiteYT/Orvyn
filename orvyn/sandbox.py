"""Tiny exec wrapper. Install the kernel filter before Git or any offline test starts."""

import ctypes
import errno
import os
import socket
import sys


def isolate():
    try:
        lib = ctypes.CDLL("libseccomp.so.2")
    except OSError:
        lib = ctypes.CDLL("libseccomp.so")
    ptr, uint = ctypes.c_void_p, ctypes.c_uint
    lib.seccomp_init.argtypes = [uint]
    lib.seccomp_init.restype = ptr
    lib.seccomp_rule_add.argtypes = [ptr, uint, ctypes.c_int, uint]
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_load.argtypes = [ptr]
    lib.seccomp_release.argtypes = [ptr]
    ctx = lib.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    if not ctx:
        raise OSError("Filter allocation failed")
    try:
        for name in (
            "socket",
            "connect",
            "sendto",
            "sendmsg",
            "sendmmsg",
            "io_uring_setup",
            "ptrace",
            "process_vm_writev",
            "pidfd_getfd",
            "setns",
            "bpf",
        ):
            number = lib.seccomp_syscall_resolve_name(name.encode())
            if number == -1 or lib.seccomp_rule_add(
                ctx, 0x50000 | errno.EPERM, number, 0
            ):
                raise OSError("Filter rule unavailable")
        if lib.seccomp_load(ctx):
            raise OSError("Kernel denied network isolation")
    finally:
        lib.seccomp_release(ctx)
    # Prove the filter actually took effect before accepting any runner work.
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    except OSError as exc:
        if exc.errno != errno.EPERM:
            raise
    else:
        probe.close()
        raise OSError("Runner network isolation failed")


def main(argv):
    try:
        isolate()
    except (OSError, AttributeError):
        sys.exit("Network isolation unavailable. Require Linux libseccomp.")
    if argv:
        if getattr(sys, "frozen", False):
            for key in tuple(os.environ):
                if key.startswith("_PYI_"):
                    del os.environ[key]
        os.execvp(argv[0], argv)


if __name__ == "__main__":
    main(sys.argv[1:])
