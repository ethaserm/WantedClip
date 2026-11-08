import ctypes
import types

import cv2
import numpy as np

from freeopusclip import winpath
from freeopusclip.brand import prepare_logo
from freeopusclip.winpath import ascii_path, read_image, write_image


def test_images_round_trip_through_a_folder_with_accents(tmp_path):
    folder = tmp_path / "Zoë Müller" / "日本語"
    folder.mkdir(parents=True)
    img = np.zeros((40, 80, 4), np.uint8)
    img[:] = (10, 200, 30, 255)
    path = folder / "logo.png"
    assert write_image(path, img) and path.is_file()
    back = read_image(path, cv2.IMREAD_UNCHANGED)
    assert back.shape == img.shape and tuple(back[5, 5]) == (10, 200, 30, 255)
    assert prepare_logo(path, (360, 640), {"logo_size": "large"}) is not None        # the logo loader uses the same route


def test_missing_or_broken_files_give_none_or_false(tmp_path):
    assert read_image(tmp_path / "nope.png", cv2.IMREAD_COLOR) is None
    (tmp_path / "empty.png").write_bytes(b"")
    assert read_image(tmp_path / "empty.png", cv2.IMREAD_COLOR) is None
    (tmp_path / "junk.png").write_bytes(b"not a picture")
    assert read_image(tmp_path / "junk.png", cv2.IMREAD_COLOR) is None
    assert write_image(tmp_path / "missing_folder" / "x.png", np.zeros((4, 4, 3), np.uint8)) is False


def test_ascii_paths_and_other_systems_are_left_alone(monkeypatch):
    assert ascii_path("C:/Users/Sam/x.onnx") == "C:/Users/Sam/x.onnx"
    monkeypatch.setattr(winpath.sys, "platform", "linux")
    assert ascii_path("/home/zoë/x.onnx") == "/home/zoë/x.onnx"


def test_on_windows_a_non_ascii_path_gets_its_short_ascii_name(monkeypatch):
    calls = []

    def fake_short(path, buf, size):
        calls.append(path)
        buf.value = "C:\\Users\\ZOE~1\\x.onnx"
        return len(buf.value)
    monkeypatch.setattr(winpath.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(kernel32=types.SimpleNamespace(GetShortPathNameW=fake_short)), raising=False)
    assert ascii_path("C:\\Users\\Zoë\\x.onnx") == "C:\\Users\\ZOE~1\\x.onnx" and calls == ["C:\\Users\\Zoë\\x.onnx"]


def test_if_windows_cannot_shorten_the_path_it_is_returned_unchanged(monkeypatch):
    monkeypatch.setattr(winpath.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(kernel32=types.SimpleNamespace(GetShortPathNameW=lambda *a: 0)), raising=False)
    assert ascii_path("C:\\Users\\Zoë\\x.onnx") == "C:\\Users\\Zoë\\x.onnx"
    monkeypatch.delattr(ctypes, "windll")                                  # not actually Windows: no windll at all
    assert ascii_path("C:\\Users\\Zoë\\x.onnx") == "C:\\Users\\Zoë\\x.onnx"
