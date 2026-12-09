"""Restrict conversion subprocesses to staged files and read-only runtime paths."""
import ctypes
import os
from pathlib import Path
import platform
import sys

# Linux allocates the same syscall identifiers on the supported container architectures.
CREATE_RULESET, ADD_RULE, RESTRICT_SELF = 444, 445, 446
PR_SET_NO_NEW_PRIVS = 38
EXECUTE, WRITE_FILE, READ_FILE, READ_DIR = (1 << n for n in range(4))
READ = EXECUTE | READ_FILE | READ_DIR


class Ruleset(ctypes.Structure):
    _fields_ = [("filesystem", ctypes.c_uint64), ("network", ctypes.c_uint64)]


class PathRule(ctypes.Structure):
    _layout_ = "ms"
    _pack_ = 1
    _fields_ = [("access", ctypes.c_uint64), ("fd", ctypes.c_int32)]


def restrict(workspace):
    if platform.system() != "Linux" or platform.machine() not in {"x86_64", "aarch64"}:
        return False
    libc = ctypes.CDLL(None, use_errno=True)
    abi = libc.syscall(CREATE_RULESET, None, 0, 1)
    if abi < 3:
        return False
    fs = (1 << 15) - 1
    attr = Ruleset(fs, 3 if abi >= 4 else 0)
    fd = libc.syscall(CREATE_RULESET, ctypes.byref(attr), 16 if abi >= 4 else 8, 0)
    if fd < 0:
        return False

    def add(path, access):
        try:
            path_fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        except FileNotFoundError:
            return True
        try:
            if not Path(path).is_dir():
                access &= EXECUTE | WRITE_FILE | READ_FILE
            rule = PathRule(access, path_fd)
            return libc.syscall(ADD_RULE, fd, 1, ctypes.byref(rule), 0) == 0
        finally:
            os.close(path_fd)

    try:
        runtime = {"/usr", "/lib", "/lib64", "/bin", "/etc/fonts", "/etc/ld.so.cache",
                   "/etc/localtime", "/etc/mime.types", "/etc/libreoffice", "/etc/clamav", "/var/lib/clamav", "/dev/urandom", "/dev/random", "/sys/devices/system/cpu",
                   str(Path(__file__).resolve().parent), sys.base_prefix}
        runtime.update(str(Path(p).absolute()) for p in sys.path if p and "site-packages" in p)
        runtime.update(path for path in os.environ.get("PYTHONPATH", "").split(os.pathsep)
                       if path and Path(path).resolve() != Path(__file__).resolve().parent.parent)
        if not all(add(path, READ) for path in runtime):
            return False
        if not add(workspace, fs) or not add("/dev/null", READ_FILE | WRITE_FILE):
            return False
        return libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) == 0 and libc.syscall(RESTRICT_SELF, fd, 0) == 0 and abi >= 4
    finally:
        os.close(fd)


def isolated_main():
    import json
    import resource

    os.umask(0o077)
    config = json.load(sys.stdin)
    timeout = config["timeout"]
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (128 * 1024 * 1024,) * 2)
    resource.setrlimit(resource.RLIMIT_AS, (2 * 1024**3,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (timeout, timeout + 2))
    resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
    try:
        secured = restrict(Path.cwd())
        if config["require_sandbox"] and not secured:
            raise ValueError("The conversion sandbox is unavailable.")
        from backend import engines

        if config["action"] == "inspect":
            if config["scan"]:
                import subprocess
                try:
                    result = subprocess.run(["clamscan", "--no-summary", "--", config["source"]],
                                            capture_output=True, timeout=timeout, check=False)
                except (OSError, subprocess.TimeoutExpired):
                    raise ValueError("The configured malware scanner is unavailable.") from None
                if result.returncode != 0:
                    raise ValueError("The file could not pass the malware scan.")
            result = {"format": engines.detect(Path(config["source"]).resolve(), config["filename"])}
        else:
            engines.convert(config["tool"], [Path(p).resolve() for p in config["sources"]], config["formats"],
                            config["output"], config["settings"], Path(config["target"]).resolve())
            result = {"ok": True}
    except ValueError as exc:
        result = {"error": str(exc)[:280] or "The engine could not process this file."}
    except Exception:
        result = {"error": "The engine could not process this file."}
    print(json.dumps(result))


if __name__ == "__main__":
    isolated_main()
