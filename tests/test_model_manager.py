import os
import json
import pytest

from app.services import model_manager as mm
from app.services.field_mapper import parse_to_invoice_data


def test_model_manager_skips_and_heals(tmp_path, monkeypatch):
    """A registered file counts as installed only when its size matches."""
    target = tmp_path / "artifact.bin"
    target.write_bytes(b"x" * 500)

    # Unmanaged but present + non-empty -> trusted.
    assert mm.is_installed(str(target)) is True

    # Register a wrong (larger) expected size -> treated as truncated/not installed.
    monkeypatch.setattr(mm, "MANIFEST_PATH", str(tmp_path / ".manifest.json"))
    mm._update_manifest("artifact.bin", 9999)
    assert mm.is_installed(str(target)) is False

    # Correct size -> installed again.
    mm._update_manifest("artifact.bin", 500)
    assert mm.is_installed(str(target)) is True


def test_download_to_skips_when_installed(tmp_path, monkeypatch):
    """download_to must not hit the network when the file is already valid."""
    monkeypatch.setattr(mm, "MANIFEST_PATH", str(tmp_path / ".manifest.json"))
    dest = tmp_path / "already.gguf"
    dest.write_bytes(b"y" * 2048)
    mm._update_manifest("already.gguf", 2048)

    def _boom(*a, **k):  # network access would raise
        raise AssertionError("download_to attempted a network request for an installed file")

    monkeypatch.setattr(mm.urllib.request, "urlopen", _boom)
    assert mm.download_to("http://example/x", str(dest), "test") is True


def test_download_to_rejects_partial(tmp_path, monkeypatch):
    """A response smaller than min_bytes is rejected and leaves no artifact behind."""
    monkeypatch.setattr(mm, "MANIFEST_PATH", str(tmp_path / ".manifest.json"))
    dest = tmp_path / "partial.bin"

    class _FakeResp:
        headers = {"Content-Length": "3"}
        def read(self, n): return b"abc" if not getattr(self, "_done", False) else b""
        def __enter__(self):
            self._done = False
            return self
        def __exit__(self, *a):
            return False

    def _fake_urlopen(req, timeout=0):
        r = _FakeResp()
        # deliver 3 bytes then EOF
        seq = [b"abc", b""]
        r.read = lambda n, s=iter(seq): next(s)
        return r

    monkeypatch.setattr(mm.urllib.request, "urlopen", _fake_urlopen)
    assert mm.download_to("http://example/x", str(dest), "test", min_bytes=1024) is False
    assert not os.path.exists(dest)
    assert not os.path.exists(str(dest) + ".part")


def test_field_mapper_no_fabricated_data():
    """Empty extraction must not invent supplier/address/line-item values."""
    pages = [{"raw_text": "", "tables": []}]
    data = parse_to_invoice_data(pages)
    assert data.supplier_address == ""
    assert data.place_of_supply == ""
    assert data.line_items == []
    # State codes are empty (not a fabricated default) when GSTINs are absent.
    assert data.supplier_state_code == ""
    assert data.recipient_state_code == ""
