"""Transaction-based multi-run undo history stored in .sortinghat/history.json."""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Sequence

from sortinghat.errors import RecoverableError, UndoError
from sortinghat.moves import MoveRecord, safe_move

logger = logging.getLogger(__name__)

HISTORY_VERSION = 1
HISTORY_DIR = ".sortinghat"
HISTORY_FILE = "history.json"


@dataclass
class Transaction:
    run_id: str
    timestamp: str
    source_dir: str
    destination_root: str
    modes: List[str]
    dry_run: bool
    operations: List[MoveRecord] = field(default_factory=list)
    undone: bool = False

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "timestamp": self.timestamp,
            "source_dir": self.source_dir,
            "destination_root": self.destination_root,
            "modes": self.modes,
            "dry_run": self.dry_run,
            "undone": self.undone,
            "operations": [asdict(op) for op in self.operations],
        }

    @classmethod
    def from_dict(cls, data: dict) -> Transaction:
        ops = [MoveRecord(**r) for r in data.get("operations", [])]
        return cls(
            run_id=data["run_id"],
            timestamp=data["timestamp"],
            source_dir=data["source_dir"],
            destination_root=data["destination_root"],
            modes=list(data.get("modes", [])),
            dry_run=bool(data.get("dry_run", False)),
            operations=ops,
            undone=bool(data.get("undone", False)),
        )


@dataclass
class HistoryStore:
    version: int = HISTORY_VERSION
    transactions: List[Transaction] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "transactions": [t.to_dict() for t in self.transactions],
        }

    @classmethod
    def from_dict(cls, data: dict) -> HistoryStore:
        txs = [Transaction.from_dict(t) for t in data.get("transactions", [])]
        return cls(version=int(data.get("version", HISTORY_VERSION)), transactions=txs)


def history_path(root: Path) -> Path:
    return root / HISTORY_DIR / HISTORY_FILE


def load_history(root: Path) -> HistoryStore:
    path = history_path(root)
    if not path.is_file():
        return HistoryStore()
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return HistoryStore.from_dict(data)
    except (json.JSONDecodeError, OSError, KeyError) as exc:
        raise UndoError(f"Failed to load history from {path}: {exc}") from exc


def save_history(root: Path, store: HistoryStore) -> Path:
    path = history_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(store.to_dict(), f, indent=2)
    tmp.replace(path)
    return path


def create_transaction(
    *,
    source_dir: Path,
    destination_root: Path,
    modes: Sequence[str],
    dry_run: bool,
    operations: List[MoveRecord],
    run_id: str | None = None,
) -> Transaction:
    return Transaction(
        run_id=run_id or uuid.uuid4().hex[:12],
        timestamp=datetime.now(timezone.utc).isoformat(),
        source_dir=str(source_dir.resolve()),
        destination_root=str(destination_root.resolve()),
        modes=list(modes),
        dry_run=dry_run,
        operations=list(operations),
        undone=False,
    )


def append_transaction(root: Path, transaction: Transaction) -> Path:
    store = load_history(root)
    store.transactions.append(transaction)
    return save_history(root, store)


def list_transactions(root: Path, *, include_undone: bool = False) -> List[Transaction]:
    store = load_history(root)
    if include_undone:
        return list(store.transactions)
    return [t for t in store.transactions if not t.undone]


def get_transaction(root: Path, run_id: str) -> Transaction:
    for tx in load_history(root).transactions:
        if tx.run_id == run_id:
            return tx
    raise UndoError(f"No transaction with run_id={run_id!r}")


def preview_undo(root: Path, run_id: str | None = None) -> dict:
    """Return planned restore operations without executing."""
    tx = _resolve_transaction(root, run_id)
    if tx.undone:
        raise UndoError(f"Transaction {tx.run_id} was already undone")

    planned: list[dict] = []
    skipped: list[dict] = []
    for record in reversed(tx.operations):
        original = Path(record.original_path)
        new = Path(record.new_path)
        if not new.exists():
            skipped.append({"from": str(new), "to": str(original), "reason": "source missing"})
            continue
        planned.append({"from": str(new), "to": str(original)})

    return {
        "run_id": tx.run_id,
        "timestamp": tx.timestamp,
        "restore_count": len(planned),
        "skipped_count": len(skipped),
        "planned": planned,
        "skipped": skipped,
    }


def _resolve_transaction(root: Path, run_id: str | None) -> Transaction:
    store = load_history(root)
    if run_id:
        return get_transaction(root, run_id)
    for tx in reversed(store.transactions):
        if not tx.undone and not tx.dry_run and tx.operations:
            return tx
    raise UndoError("No undoable transaction found")


def execute_undo(root: Path, run_id: str | None = None, *, dry_run: bool = False) -> dict:
    tx = _resolve_transaction(root, run_id)
    preview = preview_undo(root, tx.run_id)

    if dry_run:
        return {**preview, "dry_run": True, "restored": 0}

    restored = 0
    errors: list[str] = []
    for step in preview["planned"]:
        new = Path(step["from"])
        original = Path(step["to"])
        original.parent.mkdir(parents=True, exist_ok=True)
        try:
            safe_move(new, original)
            restored += 1
        except OSError as exc:
            msg = f"Failed to restore {new} -> {original}: {exc}"
            errors.append(msg)
            logger.error(msg)
            raise RecoverableError(msg) from exc

    store = load_history(root)
    for i, t in enumerate(store.transactions):
        if t.run_id == tx.run_id:
            store.transactions[i].undone = True
            break
    save_history(root, store)

    return {
        **preview,
        "dry_run": False,
        "restored": restored,
        "errors": errors,
    }
