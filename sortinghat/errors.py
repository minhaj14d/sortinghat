"""Explicit error categories for SortingHat operations."""

from __future__ import annotations


class SortingHatError(Exception):
    """Base error for all SortingHat failures."""

    recoverable: bool = False

    def __init__(self, message: str, *, detail: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail


class RecoverableError(SortingHatError):
    """Operation can continue; individual file or step failed."""

    recoverable = True


class FatalError(SortingHatError):
    """Operation must stop."""

    recoverable = False


class ConfigurationError(FatalError):
    """Invalid or missing configuration."""


class ScanError(RecoverableError):
    """Directory scan partial failure."""


class MoveError(RecoverableError):
    """Single file move failed."""


class UndoError(SortingHatError):
    """Undo operation failure."""


class DependencyError(FatalError):
    """Optional dependency missing for requested feature."""
