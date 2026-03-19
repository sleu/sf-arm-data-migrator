"""
Migration Reporter — collects per-object results and produces a summary.
"""

import csv
import logging
from datetime import datetime

log = logging.getLogger(__name__)


class MigrationReporter:

    def __init__(self):
        self._results: list[dict] = []

    # ── Recording methods ─────────────────────────────────────────────────

    def record_result(self, object_name: str, success: int, failed: int, failed_records: list) -> None:
        self._results.append({
            "object": object_name,
            "status": "migrated",
            "success": success,
            "failed": failed,
            "failed_records": failed_records,
            "error": None,
        })

    def record_skip(self, object_name: str, reason: str) -> None:
        self._results.append({
            "object": object_name,
            "status": "skipped",
            "success": 0,
            "failed": 0,
            "failed_records": [],
            "error": reason,
        })

    def record_error(self, object_name: str, error: str) -> None:
        self._results.append({
            "object": object_name,
            "status": "error",
            "success": 0,
            "failed": 0,
            "failed_records": [],
            "error": error,
        })

    def record_update(self, object_name: str, success: int, failed: int, failed_records: list) -> None:
        self._results.append({
            "object": object_name,
            "status": "updated",
            "success": success,
            "failed": failed,
            "failed_records": failed_records,
            "error": None,
        })

    # ── Summary ───────────────────────────────────────────────────────────

    def print_summary(self, elapsed: float) -> None:
        log.info("\n" + "=" * 60)
        log.info("MIGRATION SUMMARY")
        log.info("=" * 60)

        total_success = 0
        total_failed = 0

        for r in self._results:
            status_icon = {"migrated": "✓", "updated": "↻", "skipped": "⊘", "error": "✗"}.get(r["status"], "?")
            line = f"  {status_icon} {r['object']}: {r['status']}"
            if r["status"] in ("migrated", "updated"):
                line += f" ({r['success']} ok, {r['failed']} failed)"
                total_success += r["success"]
                total_failed += r["failed"]
            elif r["error"]:
                line += f" — {r['error']}"
            log.info(line)

        log.info("-" * 60)
        log.info(f"  Total inserted: {total_success}")
        log.info(f"  Total failed:   {total_failed}")
        log.info(f"  Elapsed:        {elapsed}s")
        log.info("=" * 60)

    # ── CSV export ────────────────────────────────────────────────────────

    def save_report(self, path: str) -> None:
        rows = []
        for r in self._results:
            if r["failed_records"]:
                for fr in r["failed_records"]:
                    rows.append({
                        "object": r["object"],
                        "status": r["status"],
                        "source_id": fr.get("source_id"),
                        "errors": "; ".join(str(e) for e in (fr.get("errors") or [])),
                    })
            else:
                rows.append({
                    "object": r["object"],
                    "status": r["status"],
                    "success": r["success"],
                    "failed": r["failed"],
                    "error": r.get("error", ""),
                })

        if not rows:
            log.info("No results to write.")
            return

        fieldnames = list(rows[0].keys())
        # Ensure all keys across all rows are present
        for row in rows:
            for k in row:
                if k not in fieldnames:
                    fieldnames.append(k)

        with open(path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)

        log.info(f"Report saved to {path}")
