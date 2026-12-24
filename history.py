"""Undo/redo history for the participants table."""


class History:
    def __init__(self, initial, limit: int = 100):
        self.current = initial
        self.limit = limit
        self._undo = []
        self._redo = []

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def record(self, state) -> bool:
        """Remember a new state. Returns False if nothing changed."""
        if state == self.current:
            return False
        self._undo.append(self.current)
        del self._undo[:-self.limit]
        self._redo.clear()
        self.current = state
        return True

    def undo(self):
        if not self._undo:
            return None
        self._redo.append(self.current)
        self.current = self._undo.pop()
        return self.current

    def redo(self):
        if not self._redo:
            return None
        self._undo.append(self.current)
        self.current = self._redo.pop()
        return self.current
