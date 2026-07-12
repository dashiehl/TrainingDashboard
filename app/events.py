"""Minimal connect/emit event helper, replacing PyQt's pyqtSignal now that the
UI layer is Flet rather than Qt. Listeners are plain callables invoked
directly (synchronously, on whatever thread calls emit) -- background sync
workers call emit() from a daemon thread, and UI-side listeners are
responsible for calling control.update()/page.update() themselves afterward."""


class Signal:
    def __init__(self):
        self._listeners = []

    def connect(self, fn) -> None:
        self._listeners.append(fn)

    def disconnect(self, fn) -> None:
        if fn in self._listeners:
            self._listeners.remove(fn)

    def emit(self, *args, **kwargs) -> None:
        for fn in list(self._listeners):
            fn(*args, **kwargs)
