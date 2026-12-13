"""Screenshot helpers: rectangles, grabbing and colour counting.

PIL is real; only the screen grab is replaced, so no pixel is read from the
developer's display and no image is written outside the test's temp folder.
"""
from __future__ import annotations

from types import SimpleNamespace

from PIL import Image

from mesadock.ui import capture


class _Window:
    def __init__(self, x=10, y=20, width=100, height=50) -> None:
        self.x, self.y, self.width, self.height = x, y, width, height
        self.updated = 0

    def update_idletasks(self) -> None:
        self.updated += 1

    def winfo_rootx(self) -> int:
        return self.x

    def winfo_rooty(self) -> int:
        return self.y

    def winfo_width(self) -> int:
        return self.width

    def winfo_height(self) -> int:
        return self.height


class _Grab:
    def __init__(self) -> None:
        self.bbox = None
        self.options = None

    def __call__(self, bbox=None, **kwargs):
        self.bbox = bbox
        self.options = kwargs
        width = max(1, bbox[2] - bbox[0])
        height = max(1, bbox[3] - bbox[1])
        return Image.new("RGB", (width, height), (255, 0, 0))


def test_screen_scale_is_one_for_a_per_monitor_aware_process():
    assert capture.screen_scale() == 1.0


def test_window_rect_adds_the_padding_and_keeps_at_least_one_pixel():
    window = _Window()
    assert capture.window_rect(window) == (10, 20, 110, 70)
    assert capture.window_rect(window, pad=2) == (8, 18, 112, 72)
    assert window.updated == 2

    tiny = _Window(width=0, height=0)
    assert capture.window_rect(tiny) == (10, 20, 11, 21)


def test_grab_window_saves_the_requested_rectangle(tmp_path, monkeypatch):
    grab = _Grab()
    monkeypatch.setattr(capture, "ImageGrab", SimpleNamespace(grab=grab))
    target = tmp_path / "shots" / "dock.png"

    image = capture.grab_window(_Window(), target, pad=4)
    assert image.size == (108, 58)
    assert grab.bbox == (6, 16, 114, 74)
    assert grab.options["all_screens"] is True
    assert grab.options["include_layered_windows"] is True
    assert target.exists()


def test_colour_stats_lists_the_most_common_colours_first():
    image = Image.new("RGB", (3, 1))
    image.putpixel((0, 0), (255, 0, 0))
    image.putpixel((1, 0), (255, 0, 0))
    image.putpixel((2, 0), (0, 0, 255))

    assert capture.colour_stats(image) == [(2, (255, 0, 0)), (1, (0, 0, 255))]
    assert capture.colour_stats(image, limit=1) == [(2, (255, 0, 0))]


def test_has_colour_counts_pixels_within_the_tolerance():
    image = Image.new("RGB", (3, 1))
    image.putpixel((0, 0), (255, 0, 0))
    image.putpixel((1, 0), (250, 2, 1))
    image.putpixel((2, 0), (0, 0, 255))

    assert capture.has_colour(image, (255, 0, 0)) == 2
    assert capture.has_colour(image, (255, 0, 0), tolerance=0) == 1
    assert capture.has_colour(image, (0, 255, 0)) == 0


def test_open_folder_hands_the_path_to_the_shell(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(capture.os, "startfile", opened.append, raising=False)
    capture.open_folder(tmp_path)
    assert opened == [str(tmp_path)]


def test_open_folder_stays_quiet_when_the_shell_refuses(tmp_path, monkeypatch):
    def boom(path):
        raise OSError("no handler")

    monkeypatch.setattr(capture.os, "startfile", boom, raising=False)
    capture.open_folder(tmp_path)

    monkeypatch.delattr(capture.os, "startfile", raising=False)
    capture.open_folder(tmp_path)
