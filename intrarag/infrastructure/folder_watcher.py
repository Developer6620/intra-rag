import queue
import time
from collections.abc import Callable
from pathlib import Path

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer
from watchdog.observers.polling import PollingObserver

from ..application.folder_sync import FolderSync
from ..domain.documents import SUPPORTED_TYPES, is_supported
from ..domain.errors import ServiceUnavailable

_QUIET_SECONDS = 2  # after the last change, so a large file can finish copying
_RETRY_SECONDS = 15
_CHANGES = frozenset({"created", "modified", "moved", "deleted"})


class _ChangeCollector(FileSystemEventHandler):
    """Only notes which file changed. The slow work happens in watch()."""

    def __init__(self, folder: Path, changes: queue.SimpleQueue[str]):
        self._folder = folder
        self._changes = changes

    def on_any_event(self, event: FileSystemEvent) -> None:
        if event.is_directory or event.event_type not in _CHANGES:
            return
        # A rename has an old and a new name, and both need a look
        for path in filter(None, (event.src_path, event.dest_path)):
            if Path(path).parent == self._folder:
                self._changes.put(Path(path).name)


def _is_temporary(name: str) -> bool:
    return name.startswith(("~$", "."))  # Office lock files and hidden files


def watch(sync: FolderSync, by_polling: bool, report: Callable[[str], None]) -> None:
    """Keep the folder and the stored chunks matched until interrupted."""
    sync.folder.mkdir(exist_ok=True)
    changes: queue.SimpleQueue[str] = queue.SimpleQueue()
    # Change events do not reach a Docker container on Windows, so it has to poll
    observer = PollingObserver() if by_polling else Observer()
    observer.schedule(_ChangeCollector(sync.folder, changes), str(sync.folder))
    observer.start()
    try:
        for name in sync.known_files():  # what changed while nobody was watching
            changes.put(name)
        _handle_changes(sync, changes, report)
    finally:
        observer.stop()
        observer.join()


def _handle_changes(
    sync: FolderSync, changes: queue.SimpleQueue[str], report: Callable[[str], None]
) -> None:
    due: dict[str, float] = {}  # file name -> when to handle it
    ignored: set[str] = set()  # reported once each
    while True:
        try:
            name = changes.get(timeout=0.5)
        except queue.Empty:
            pass
        else:
            if _is_temporary(name):
                continue
            if is_supported(name):
                due[name] = time.monotonic() + _QUIET_SECONDS  # each change restarts the wait
            elif name not in ignored:
                ignored.add(name)
                report(f"Ignored  {name} (only {', '.join(sorted(SUPPORTED_TYPES))})")
            continue  # empty the queue first

        now = time.monotonic()
        for name in [name for name, when in due.items() if when <= now]:
            del due[name]
            try:
                done = sync.sync(name)
            except (ServiceUnavailable, PermissionError) as error:
                due[name] = time.monotonic() + _RETRY_SECONDS
                report(f"Waiting  {name}: {error}. Trying again in {_RETRY_SECONDS}s")
            else:
                if done:
                    outcome, detail = done
                    report(f"{outcome:<8} {name}" + (f" ({detail})" if detail else ""))
