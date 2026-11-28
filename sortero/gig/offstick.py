"""Read a database on a stick from a copy on this computer, never in place.

Opening exportLibrary.db with SQLite where it lies on a FAT32 stick made
macOS tag the file (com.apple.provenance). FAT32 can't hold that, so macOS
wrote it to a "._exportLibrary.db" beside it: after the export had swept such
files away, and on a stick rekordbox then called corrupted. Reading a copy
leaves the stick exactly as the export wrote it.
"""
import contextlib, os, shutil, tempfile


@contextlib.contextmanager
def copy_of(path):
    """The path of a private copy of `path`, removed afterwards. Raises OSError."""
    with tempfile.TemporaryDirectory(prefix="sortero-read-") as folder:
        local = os.path.join(folder, os.path.basename(path))
        # copyfile, not copy2: the bytes only, no xattrs or times
        shutil.copyfile(path, local)
        # A write-ahead log holds changes not yet in the database itself
        if os.path.isfile(path + "-wal"):
            shutil.copyfile(path + "-wal", local + "-wal")
        yield local
