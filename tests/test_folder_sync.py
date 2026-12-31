import pytest

from intrarag.application.folder_sync import SyncOutcome
from intrarag.domain.errors import ModelUnavailable


@pytest.fixture
def stored(container):
    def texts():
        store, name = container.store, container.settings.collection
        return [p.text for p in store.closest(name, [1.0, 1.0, 1.0], 50)] if store.has(name) else []

    return texts


def test_replacing_a_file_leaves_no_old_chunks(container, stored):
    sync = container.folder_sync
    (sync.folder / "a.txt").write_text("old text")
    sync.sync("a.txt")
    (sync.folder / "a.txt").write_text("new text")
    assert sync.sync("a.txt")[0] is SyncOutcome.STORED
    assert stored() == ["new text"]
    assert sync.sync("a.txt")[0] is SyncOutcome.SKIPPED


def test_deleting_a_file_removes_its_chunks(container, stored):
    sync = container.folder_sync
    (sync.folder / "a.txt").write_text("text")
    sync.sync("a.txt")
    (sync.folder / "a.txt").unlink()
    assert sync.known_files() == {"a.txt"}
    assert sync.sync("a.txt")[0] is SyncOutcome.REMOVED
    assert stored() == []


def test_damaged_file_is_reported(container):
    (container.folder_sync.folder / "bad.pdf").write_text("not a pdf")
    assert container.folder_sync.sync("bad.pdf")[0] is SyncOutcome.FAILED


def test_old_version_survives_when_the_model_is_down(container, stored):
    sync = container.folder_sync
    (sync.folder / "a.txt").write_text("old text")
    sync.sync("a.txt")
    (sync.folder / "a.txt").write_text("new text")
    container.ollama.down = True
    with pytest.raises(ModelUnavailable):
        sync.sync("a.txt")
    assert stored() == ["old text"]
