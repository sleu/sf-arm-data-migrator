"""
Salesforce Cross-Org Data Migration
------------------------------------
Migrates data from a source Salesforce org to a target org using
simple_salesforce. Automatically resolves field intersections via
describe(), remaps lookup IDs, and produces a full migration report.

Usage:
    python migrate.py              # create-only (default)
    python migrate.py --update     # also update already-migrated records

Dependencies:
    pip install simple-salesforce tqdm
"""

import argparse
import time
import logging
from datetime import datetime
from pathlib import Path

from tqdm import tqdm

from auth import get_connections
from config import OBJECTS_TO_MIGRATE, MIGRATION_SETTINGS, PRE_MAPPED_OBJECTS
from field_utils import classify_fields
from id_mapper import IDMapper
from reporter import MigrationReporter

# ── Logging setup ────────────────────────────────────────────────────────────
Path("logs").mkdir(exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(f"logs/migration_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"),
        logging.StreamHandler()
    ]
)
log = logging.getLogger(__name__)


# ── Core migration functions ──────────────────────────────────────────────────

def fetch_records(sf_source, object_name: str, fields: set, where_clause: str = "") -> list:
    """Query all records from the source org for a given object."""
    field_list = ", ".join(sorted(fields))
    query = f"SELECT {field_list} FROM {object_name}"
    if where_clause:
        query += f" WHERE {where_clause}"

    log.info(f"[{object_name}] Querying source: {query[:120]}...")

    try:
        result = sf_source.query_all(query)
        records = result.get("records", [])
        # Strip the API metadata block from each record
        for r in records:
            r.pop("attributes", None)
        log.info(f"[{object_name}] Fetched {len(records)} records")
        return records
    except Exception as e:
        log.error(f"[{object_name}] Query failed: {e}")
        raise


def remap_lookup_ids(records: list, lookup_fields: list, id_mapper: IDMapper, object_name: str) -> list:
    """
    Replace source record IDs in lookup/master-detail fields with
    the corresponding target org IDs using the IDMapper.
    """
    if not lookup_fields:
        return records

    remapped = []
    skipped = 0

    for record in records:
        r = dict(record)
        skip_record = False

        for field_info in lookup_fields:
            field_name = field_info["name"]
            ref_object = field_info["referenceTo"]
            source_id = r.get(field_name)

            if source_id is None:
                continue  # nullable lookup, leave as None

            target_id = id_mapper.get_target_id(ref_object, source_id)

            if target_id:
                r[field_name] = target_id
            elif field_info.get("nillable", True):
                # Field is optional — null it out rather than failing
                log.warning(
                    f"[{object_name}] No target ID for {field_name}={source_id} "
                    f"({ref_object}). Setting to null (field is nillable)."
                )
                r[field_name] = None
            else:
                # Required lookup with no mapping — skip the record
                log.warning(
                    f"[{object_name}] Skipping record — required lookup "
                    f"{field_name}={source_id} has no target mapping."
                )
                skip_record = True
                skipped += 1
                break

        if not skip_record:
            remapped.append(r)

    if skipped:
        log.warning(f"[{object_name}] Skipped {skipped} records due to unmapped required lookups.")

    return remapped


def insert_records(sf_target, object_name: str, records: list, batch_size: int = 200, use_serial: bool = False) -> list:
    """
    Bulk insert records into the target org in batches.
    Returns a flat list of Salesforce bulk API result dicts.
    """
    if not records:
        log.info(f"[{object_name}] No records to insert.")
        return []

    all_results = []
    batches = [records[i:i + batch_size] for i in range(0, len(records), batch_size)]
    log.info(f"[{object_name}] Inserting {len(records)} records in {len(batches)} batch(es)...")

    bulk_obj = getattr(sf_target.bulk, object_name)

    for idx, batch in enumerate(tqdm(batches, desc=f"  {object_name}", unit="batch")):
        try:
            results = bulk_obj.insert(batch, batch_size=batch_size, use_serial=use_serial)
            all_results.extend(results)
        except Exception as e:
            log.error(f"[{object_name}] Batch {idx + 1} failed: {e}")
            # Record failures for every record in this batch
            for _ in batch:
                all_results.append({"success": False, "errors": [str(e)], "id": None})

    return all_results


def update_records(sf_target, object_name: str, records: list, batch_size: int = 200) -> list:
    """
    Bulk update records in the target org in batches.
    Each record must include an 'Id' field set to the target org ID.
    Returns a flat list of Salesforce bulk API result dicts.
    """
    if not records:
        log.info(f"[{object_name}] No records to update.")
        return []

    all_results = []
    batches = [records[i:i + batch_size] for i in range(0, len(records), batch_size)]
    log.info(f"[{object_name}] Updating {len(records)} records in {len(batches)} batch(es)...")

    bulk_obj = getattr(sf_target.bulk, object_name)

    for idx, batch in enumerate(tqdm(batches, desc=f"  {object_name} (update)", unit="batch")):
        try:
            results = bulk_obj.update(batch, batch_size=batch_size, use_serial=False)
            all_results.extend(results)
        except Exception as e:
            log.error(f"[{object_name}] Update batch {idx + 1} failed: {e}")
            for _ in batch:
                all_results.append({"success": False, "errors": [str(e)], "id": None})

    return all_results


def build_id_map_from_results(source_records: list, insert_results: list) -> dict:
    """
    After a successful insert, pair source IDs with newly created target IDs.
    Returns {source_id: target_id}
    """
    mapping = {}
    for src, res in zip(source_records, insert_results):
        src_id = src.get("Id")
        if src_id and res.get("success") and res.get("id"):
            mapping[src_id] = res["id"]
    return mapping

def resolve_duplicates_by_natural_key(
    sf_target,
    object_name: str,
    source_records: list,
    insert_payload: list,
    insert_results: list,
    natural_key_fields: list,
) -> dict:
    """
    For each failed insert whose error indicates DUPLICATE_VALUE, query the
    target org by the natural key fields to locate the existing record and
    return a {source_id: target_id} mapping so downstream lookups resolve.
    """
    def _soql_value(v):
        if v is None:
            return "null"
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (int, float)):
            return str(v)
        # String — escape single quotes
        return "'" + str(v).replace("'", "\\'") + "'"

    mapping = {}

    for src, payload, result in zip(source_records, insert_payload, insert_results):
        if result.get("success"):
            continue

        errors = result.get("errors", [])
        is_duplicate = any(
            "DUPLICATE_VALUE" in str(e)
            or ("FIELD_INTEGRITY_EXCEPTION" in str(e) and "already exists" in str(e))
            for e in errors
        )
        if not is_duplicate:
            continue

        src_id = src.get("Id")
        if not src_id:
            continue

        conditions = " AND ".join(
            f"{f} = {_soql_value(payload.get(f))}"
            for f in natural_key_fields
        )
        soql = f"SELECT Id FROM {object_name} WHERE {conditions} LIMIT 1"

        try:
            result_query = sf_target.query(soql)
            target_records = result_query.get("records", [])
            if target_records:
                target_id = target_records[0]["Id"]
                mapping[src_id] = target_id
                log.info(
                    f"[{object_name}] Mapped duplicate: {src_id} -> {target_id}"
                )
            else:
                log.warning(
                    f"[{object_name}] DUPLICATE_VALUE reported but no matching "
                    f"record found in target for source {src_id}. SOQL: {soql}"
                )
        except Exception as e:
            log.warning(
                f"[{object_name}] Failed to resolve duplicate for source {src_id}: {e}"
            )

    return mapping


def apply_generated_fields(
    records: list,
    generated_fields: dict,
    object_name: str,
    start_index: int = 0,
) -> list:
    """
    Inject auto-generated values for fields not present in the source schema.
    generated_fields: {"FieldName": "prefix{:02d}"} — format string receives
    a zero-based counter that increments per record.
    """
    if not generated_fields:
        return records

    counters = {field: start_index for field in generated_fields}
    generated_records = []

    for record in records:
        r = dict(record)
        for field, fmt in generated_fields.items():
            r[field] = fmt.format(counters[field])
            counters[field] += 1
        generated_records.append(r)

    log.info(f"[{object_name}] Generated values for fields: {list(generated_fields.keys())}")
    return generated_records


# ── Pre-mapping for existing objects ──────────────────────────────────────────

def pre_map_existing_objects(sf_source, sf_target, id_mapper: IDMapper) -> None:
    """
    For objects that already exist in both orgs (RecordType, User, etc.),
    query both sides, match records by a natural key, and store the
    source→target ID mappings so child lookups resolve correctly.
    """
    for obj in PRE_MAPPED_OBJECTS:
        object_name = obj["name"]
        match_key = obj["match_key"]
        where = obj.get("where", "")

        query = f"SELECT Id, {match_key} FROM {object_name}"
        if where:
            query += f" WHERE {where}"

        log.info(f"[PRE-MAP] Querying {object_name} by {match_key}...")

        try:
            source_result = sf_source.query_all(query)
            target_result = sf_target.query_all(query)
        except Exception as e:
            log.warning(f"[PRE-MAP] Failed to query {object_name}: {e}. Skipping.")
            continue

        source_records = source_result.get("records", [])
        target_records = target_result.get("records", [])

        target_by_key = {}
        for r in target_records:
            key_val = r.get(match_key)
            if key_val:
                target_by_key[key_val] = r["Id"]

        mapping = {}
        unmatched = 0
        for r in source_records:
            key_val = r.get(match_key)
            source_id = r.get("Id")
            target_id = target_by_key.get(key_val)
            if source_id and target_id:
                mapping[source_id] = target_id
            else:
                unmatched += 1

        id_mapper.store_mappings(object_name, mapping)
        log.info(
            f"[PRE-MAP] {object_name}: {len(mapping)} matched, "
            f"{unmatched} unmatched."
        )


# ── Object migration orchestrator ────────────────────────────────────────────

def migrate_object(
    sf_source,
    sf_target,
    obj_config: dict,
    id_mapper: IDMapper,
    reporter: MigrationReporter,
    settings: dict
) -> None:
    object_name = obj_config["name"]
    where_clause = obj_config.get("where", "")
    log.info(f"\n{'='*60}\nStarting migration: {object_name}\n{'='*60}")

    try:
        # 1. Resolve safe fields (creatable only, excludes Id)
        common_fields, lookup_fields = classify_fields(sf_source, sf_target, object_name)

        if not common_fields:
            log.warning(f"[{object_name}] No common fields found. Skipping.")
            reporter.record_skip(object_name, "No common fields")
            return

        # 2. Fetch records from source (include Id for mapping)
        query_fields = common_fields | {"Id"}
        records = fetch_records(sf_source, object_name, query_fields, where_clause)

        if not records:
            log.info(f"[{object_name}] No records to migrate.")
            reporter.record_skip(object_name, "No records in source")
            return

        # 2b. Handle already-migrated records
        already_migrated = id_mapper.get_mapped_source_ids(object_name)

        # If --update mode and this object opts in, update existing records first
        if settings.get("update_mode") and obj_config.get("update_existing"):
            update_src = [r for r in records if r.get("Id") in already_migrated]
            if update_src:
                log.info(f"[{object_name}] Updating {len(update_src)} already-mapped records.")
                updateable_fields, update_lookups = classify_fields(
                    sf_source, sf_target, object_name, mode="update"
                )
                fetched_field_names = set(update_src[0].keys())
                fields_to_update = (updateable_fields & fetched_field_names) | {"Id"}
                update_payload = [
                    {k: v for k, v in r.items() if k in fields_to_update}
                    for r in update_src
                ]
                if settings.get("remap_lookups", True):
                    update_payload = remap_lookup_ids(
                        update_payload, update_lookups, id_mapper, object_name
                    )
                for rec in update_payload:
                    rec["Id"] = id_mapper.get_target_id(object_name, rec["Id"])
                upd_results = update_records(
                    sf_target, object_name, update_payload,
                    batch_size=settings.get("batch_size", 200)
                )
                upd_success = sum(1 for r in upd_results if r.get("success"))
                upd_failed = len(upd_results) - upd_success
                upd_failed_records = [
                    {"source_id": update_src[i].get("Id"), "errors": r.get("errors")}
                    for i, r in enumerate(upd_results) if not r.get("success")
                ]
                reporter.record_update(object_name, upd_success, upd_failed, upd_failed_records)
                log.info(f"[{object_name}] Update: ✓ {upd_success} updated | ✗ {upd_failed} failed")

        # Skip already-migrated records for the create pass
        if already_migrated:
            before = len(records)
            records = [r for r in records if r.get("Id") not in already_migrated]
            skipped = before - len(records)
            if skipped:
                log.info(f"[{object_name}] Skipped {skipped} already-migrated records.")

        if not records:
            log.info(f"[{object_name}] All records already migrated.")
            reporter.record_skip(object_name, "All records already migrated")
            return

        # 3. Remap lookup IDs
        if settings.get("remap_lookups", True):
            records = remap_lookup_ids(records, lookup_fields, id_mapper, object_name)

        # 4. Strip Id from insert payload (Salesforce rejects Id on insert)
        insert_payload = [{k: v for k, v in r.items() if k != "Id"} for r in records]

        # 4b. Inject generated field values for fields missing from source schema
        generated_fields = obj_config.get("generated_fields", {})
        if generated_fields:
            insert_payload = apply_generated_fields(
                insert_payload,
                generated_fields,
                object_name,
                start_index=len(already_migrated),
            )

        results = insert_records(
            sf_target,
            object_name,
            insert_payload,
            batch_size=settings.get("batch_size", 200),
            use_serial=obj_config.get("use_serial", False),
        )

        # 5. Build and store ID map for downstream objects (uses original records with Id)
        id_map = build_id_map_from_results(records, results)
        id_mapper.store_mappings(object_name, id_map)
        log.info(f"[{object_name}] Stored {len(id_map)} ID mappings for downstream lookups.")

        # 5b. For objects with a natural-key uniqueness constraint, resolve
        #     DUPLICATE_VALUE failures by looking up the existing target record
        #     so downstream lookups continue to work correctly.
        dup_key_fields = obj_config.get("on_duplicate_use_existing")
        if dup_key_fields:
            dup_map = resolve_duplicates_by_natural_key(
                sf_target, object_name, records, insert_payload, results, dup_key_fields
            )
            if dup_map:
                id_mapper.store_mappings(object_name, dup_map)
                log.info(
                    f"[{object_name}] Resolved {len(dup_map)} duplicate(s) "
                    f"to existing target record(s)."
                )

        # 6. Log results
        success_count = sum(1 for r in results if r.get("success"))
        failed_count = len(results) - success_count
        failed_records = [
            {"source_id": records[i].get("Id"), "errors": r.get("errors")}
            for i, r in enumerate(results) if not r.get("success")
        ]

        reporter.record_result(object_name, success_count, failed_count, failed_records)
        log.info(f"[{object_name}] ✓ {success_count} inserted | ✗ {failed_count} failed")

    except Exception as e:
        log.error(f"[{object_name}] Migration aborted: {e}", exc_info=True)
        reporter.record_error(object_name, str(e))


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Salesforce Cross-Org Migration")
    parser.add_argument(
        "--update",
        action="store_true",
        default=False,
        help="Also update already-migrated records with current source field values.",
    )
    args = parser.parse_args()

    settings = dict(MIGRATION_SETTINGS)
    settings["update_mode"] = args.update

    log.info("Salesforce Cross-Org Migration starting...")
    if args.update:
        log.info("Update mode enabled: existing records will be refreshed from source.")
    start_time = time.time()

    # Authenticate to both orgs
    sf_source, sf_target = get_connections()

    # Initialize helpers
    id_mapper = IDMapper()
    reporter = MigrationReporter()

    # Pre-load existing ID mappings if a prior partial run exists
    if MIGRATION_SETTINGS.get("resume_from_checkpoint") and Path("id_mappings.json").exists():
        id_mapper.load_from_file("id_mappings.json")
        log.info("Resumed from existing ID mappings checkpoint.")

    # Pre-map objects that already exist in both orgs (RecordType, User, etc.)
    pre_map_existing_objects(sf_source, sf_target, id_mapper)

    # Migrate each object in declared order (order matters for lookups)
    for obj_config in OBJECTS_TO_MIGRATE:
        migrate_object(
            sf_source,
            sf_target,
            obj_config,
            id_mapper,
            reporter,
            settings
        )
        # Save ID mappings after every object as a checkpoint
        id_mapper.save_to_file("id_mappings.json")

    # Final report
    elapsed = round(time.time() - start_time, 2)
    reporter.print_summary(elapsed)
    reporter.save_report(f"logs/migration_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")

    log.info(f"Migration complete in {elapsed}s.")


if __name__ == "__main__":
    main()
