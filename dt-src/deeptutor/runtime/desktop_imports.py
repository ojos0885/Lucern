"""Use build-time desktop bytecode while preserving real module paths and package resources."""

import _imp
import atexit
import hashlib
from importlib import machinery, util
import os
import sys
import zipimport


class _WindowsBytecode:
    """Read a sealed startup ZIP through one handle across Windows module imports."""

    def __init__(self, filename):
        from zipfile import ZipFile

        self.stream = ZipFile(filename)

    def get_data(self, name):
        from zipfile import BadZipFile

        try:
            return self.stream.read(name)
        except (BadZipFile, RuntimeError) as exc:
            raise ImportError("Damaged desktop bytecode archive") from exc

    def get_code(self, token):
        import marshal
        from types import CodeType

        contents = self.get_data(token + ".pyc")
        # The build emits timestamp-format CPython bytecode. Source and ABI
        # have already been matched by the finder. Reject a malformed record.
        if len(contents) < 16 or contents[:8] != util.MAGIC_NUMBER + bytes(4):
            raise ImportError("Unexpected desktop bytecode header")
        # This is the local interpreter cache built from installed source, just like zipimport.
        code = marshal.loads(memoryview(contents)[16:])  # nosec B302
        if not isinstance(code, CodeType):
            raise ImportError("Unexpected desktop bytecode payload")
        return code


class _CachedSource(machinery.SourceFileLoader):
    def __init__(self, fullname, origin, archive, token, relative):
        super().__init__(fullname, origin)
        self.archive = archive
        self.token = token
        self.relative = relative

    def get_code(self, fullname):
        try:
            code = self.archive.get_code(self.token)
        except (ImportError, OSError, ValueError, EOFError, KeyError):
            return super().get_code(fullname)
        # The compiler records the relative source path. Check it before
        # relocating filenames so a swapped token cannot load another module.
        if code is None or code.co_filename != self.relative:
            return super().get_code(fullname)
        _imp._fix_co_filename(code, self.path)
        return code


class DesktopImports:
    def __init__(self, archive, modules, roots, *, filename=None):
        self.archive = archive
        self.filename = filename
        self.modules = modules
        self.roots = roots

    def find_spec(self, fullname, path, target=None):
        row = self.modules.get(fullname)
        if not isinstance(row, (list, tuple)) or len(row) != 6:
            return None
        kind, relative, size, stamp, digest, token = row
        # Validate a row only when requested. A damaged cache must not break
        # unrelated imports or redirect the fallback loader to another source.
        base = fullname.replace(".", "/")
        if (
            not isinstance(kind, str)
            or kind not in self.roots
            or not all(part.isidentifier() for part in fullname.split("."))
            or relative not in (base + ".py", base + "/__init__.py")
            or type(size) is not int
            or type(stamp) is not int
            or not isinstance(digest, str)
            or len(digest) != 64
            or digest.strip("0123456789abcdef")
            or not isinstance(token, str)
            or not token.isidentifier()
        ):
            return None
        origin = os.path.join(self.roots[kind], *relative.split("/"))
        if path is None:
            # Preserve normal sys.path precedence for top-level packages.
            original = machinery.PathFinder.find_spec(fullname, path)
            if original is None or os.path.normcase(original.origin or "") != os.path.normcase(
                origin
            ):
                return None
        else:
            parent = os.path.dirname(origin)
            if relative.endswith("/__init__.py"):
                parent = os.path.dirname(parent)
            if parent not in path:
                return None
        try:
            stat = os.stat(origin)
            if stat.st_size != size:
                return None
            if stat.st_mtime_ns != stamp:
                # Tar/zip movers can round timestamps. Verify bytes before using the installed cache.
                with open(origin, "rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                        return None
        except OSError:
            return None
        return util.spec_from_file_location(
            fullname, origin, loader=_CachedSource(fullname, origin, self.archive, token, relative)
        )


def enable(core):
    _enable_archive(core, "_desktop_startup.zip")


def enable_math(core):
    """Use the same source, ABI and path checks in short-lived desktop workers."""
    _enable_archive(core, "_desktop_math.zip")


def _already_enabled(key):
    return any(isinstance(f, DesktopImports) and f.filename == key for f in sys.meta_path)


def _enable_archive(core, basename):
    filename = os.path.join(core, "deeptutor", basename)
    key = os.path.normcase(os.path.abspath(filename))
    if _already_enabled(key) or not os.path.isfile(filename):
        return
    pending_stream = None
    try:
        import json

        if os.name == "nt":
            from zipfile import BadZipFile

            try:
                archive = _WindowsBytecode(filename)
            except BadZipFile:
                return
            pending_stream = archive.stream
        else:
            archive = zipimport.zipimporter(filename)
        data = archive.get_data("startup-index.json")
        try:
            index = json.loads(data)
        except RecursionError:
            # An excessively nested index is unusable. Keep normal imports.
            return
        if (
            not isinstance(index, dict)
            or index.get("magic") != util.MAGIC_NUMBER.hex()
            or type(index.get("optimize")) is not int
            or index["optimize"] != sys.flags.optimize
            or not isinstance(index.get("modules"), dict)
        ):
            return
        import sysconfig

        roots = {
            "core": core,
            "stdlib": sysconfig.get_path("stdlib"),
            "site": sysconfig.get_path("purelib"),
        }
        finder = DesktopImports(archive, index["modules"], roots, filename=key)
        # A concurrent activation can finish while we read the ZIP. Serialize
        # publication with imports, keeping disk I/O outside the import lock.
        _imp.acquire_lock()
        try:
            if _already_enabled(key):
                return
            sys.meta_path.insert(sys.meta_path.index(machinery.PathFinder), finder)
            if pending_stream is not None:
                try:
                    atexit.register(pending_stream.close)
                except BaseException:
                    # The finally block closes this ZIP. A closed finder must
                    # not intercept future imports or block a later retry.
                    sys.meta_path.remove(finder)
                    raise
                pending_stream = None
        finally:
            _imp.release_lock()
    except (ImportError, KeyError, OSError, ValueError, EOFError):
        return
    finally:
        if pending_stream is not None:
            pending_stream.close()
