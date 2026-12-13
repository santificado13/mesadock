"""Small doubles for the ctypes and Tk objects the native layers call.

The functions here stand in for ``ctypes.windll.<dll>.<Function>``: they accept
the same arguments, let the tests inspect the calls, and can be given a Python
implementation that writes through the ``byref`` pointers the real API fills.
"""
from __future__ import annotations

from types import SimpleNamespace


class FakeFunction:
    """A callable that carries the argtypes/restype attributes ctypes sets."""

    def __init__(self, impl=None) -> None:
        self.impl = impl
        self.argtypes = None
        self.restype = None
        self.calls: list[tuple] = []

    def __call__(self, *args):
        self.calls.append(args)
        if self.impl is None:
            return 0
        return self.impl(*args)


class FakeLibrary:
    """A fake DLL: unknown attributes become a fresh null FakeFunction."""

    def __init__(self, **functions) -> None:
        self._functions: dict[str, FakeFunction] = {}
        for name, impl in functions.items():
            self._functions[name] = impl if isinstance(impl, FakeFunction) else FakeFunction(impl)

    def __getattr__(self, name: str) -> FakeFunction:
        if name.startswith("__"):
            raise AttributeError(name)
        function = self._functions.get(name)
        if function is None:
            function = FakeFunction()
            self._functions[name] = function
        return function


def windll(**libraries) -> SimpleNamespace:
    """A stand-in for ``ctypes.windll`` holding the given fake DLLs."""
    return SimpleNamespace(**libraries)


def set_value(pointer, value) -> None:
    """Write through a ``ctypes.byref()`` argument, as the real API would."""
    target = getattr(pointer, "_obj", pointer)
    target.value = value


def set_struct(pointer, **fields) -> None:
    """Set fields on the ctypes structure behind a ``byref()`` argument."""
    target = getattr(pointer, "_obj", pointer)
    for name, value in fields.items():
        setattr(target, name, value)
