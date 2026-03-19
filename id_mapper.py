"""
ID Mapper — maintains source → target ID mappings for lookup remapping.

Mappings are stored per-object so that when a child object references
a parent, the mapper can translate the source parent ID into the
target parent ID that was created during migration.
"""

import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)


class IDMapper:
    """Thread-safe(ish) in-memory ID mapping store with JSON persistence."""

    def __init__(self):
        # { "Account": { "001XXXXXXXXXXXX": "001YYYYYYYYYYYYY", ... }, ... }
        self._mappings: dict[str, dict[str, str]] = {}

    # ── Lookup ────────────────────────────────────────────────────────────

    def get_target_id(self, object_name: str, source_id: str) -> str | None:
        """Return the target ID for a given source ID, or None."""
        return self._mappings.get(object_name, {}).get(source_id)

    def get_mapped_source_ids(self, object_name: str) -> set:
        """Return all source IDs already mapped for a given object."""
        return set(self._mappings.get(object_name, {}).keys())

    # ── Storage ───────────────────────────────────────────────────────────

    def store_mappings(self, object_name: str, mapping: dict[str, str]) -> None:
        """Merge a {source_id: target_id} dict for an object."""
        if object_name not in self._mappings:
            self._mappings[object_name] = {}
        self._mappings[object_name].update(mapping)

    # ── Persistence ───────────────────────────────────────────────────────

    def save_to_file(self, path: str) -> None:
        """Write all mappings to a JSON file (checkpoint)."""
        Path(path).write_text(json.dumps(self._mappings, indent=2))
        log.info(f"ID mappings saved to {path}")

    def load_from_file(self, path: str) -> None:
        """Load mappings from a previously saved JSON checkpoint."""
        data = json.loads(Path(path).read_text())
        for obj, mapping in data.items():
            self.store_mappings(obj, mapping)
        log.info(f"ID mappings loaded from {path} ({sum(len(v) for v in data.values())} total)")
