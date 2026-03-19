# sf-arm-data-migrator

A generic, reusable tool for migrating data between Salesforce orgs using the Salesforce CLI and Bulk API. Automatically resolves field intersections via `describe()`, remaps lookup IDs across orgs, and produces a full migration report. Initially created for migration of data between RCA/ARM orgs.

---

## Prerequisites

- [Salesforce CLI](https://developer.salesforce.com/tools/salesforcecli) (`sf`) installed and on PATH
- Python 3.10+
- Both orgs authenticated via the CLI:
  ```bash
  sf org login web -a my-source-org
  sf org login web -a my-target-org
  ```

## Setup

```bash
pip install -r requirements.txt
export SF_SOURCE_ALIAS="my-source-org"
export SF_TARGET_ALIAS="my-target-org"
```

## Configuration

Edit `config.py` to declare which objects to migrate, in dependency order (parents before children).

### `OBJECTS_TO_MIGRATE`

An ordered list of objects to migrate. Each entry supports:

| Key | Description |
|-----|-------------|
| `name` | Salesforce API object name |
| `where` | Optional SOQL WHERE clause to filter source records |
| `update_existing` | If `True` and `--update` flag is passed, already-migrated records are also updated |
| `generated_fields` | Auto-generate field values not in the source, e.g. `{"Code": "code{:02d}"}` |
| `on_duplicate_use_existing` | List of natural key fields; on `DUPLICATE_VALUE` error, queries the target for the existing record and maps its ID |
| `use_serial` | Forces serial Bulk API mode for objects with ordering dependencies |

### `PRE_MAPPED_OBJECTS`

Objects that already exist in both orgs (e.g. `RecordType`, `Profile`, standard `Pricebook2`). Not migrated — matched by a natural key so their IDs are remapped correctly in child lookups.

| Key | Description |
|-----|-------------|
| `name` | Salesforce API object name |
| `match_key` | Field used to match source ↔ target records (must be unique) |
| `where` | Optional SOQL WHERE clause to filter the query |

### `MIGRATION_SETTINGS`

| Key | Default | Description |
|-----|---------|-------------|
| `batch_size` | `200` | Records per Bulk API batch |
| `remap_lookups` | `True` | Remap lookup/master-detail IDs |
| `resume_from_checkpoint` | `True` | Reload `id_mappings.json` if present to resume an interrupted run |

## Running the Migration

```bash
python3 migrate.py              # insert new records only (default)
python3 migrate.py --update     # also update already-migrated records
```

**Checkpoint/resume:** After each object, ID mappings are saved to `id_mappings.json`. If the run is interrupted, re-running will skip already-migrated records and pick up where it left off. Delete `id_mappings.json` to start a completely fresh migration.

A timestamped `.log` file is written to `logs/` during the run, and a timestamped CSV report is written there after each run completes.

## File Reference

| File | Purpose |
|------|---------|
| `migrate.py` | Main entry point — orchestrates the full migration pipeline |
| `config.py` | Declares which objects to migrate, in what order, and global settings |
| `auth.py` | Authenticates to both orgs using `sf org display` (no passwords needed) |
| `field_utils.py` | Inspects `describe()` metadata to determine creatable/updateable fields and lookup relationships |
| `id_mapper.py` | Maintains source→target ID mappings in memory; persists to `id_mappings.json` |
| `reporter.py` | Collects per-object success/failure counts and writes the CSV report |
