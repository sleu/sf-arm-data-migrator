"""
Field utilities for cross-org migration.

Uses the Salesforce describe() API to determine which fields exist in
both orgs, are creatable, and which are lookup/master-detail relationships.
"""

import logging

log = logging.getLogger(__name__)


def _describe_fields(sf_conn, object_name: str) -> list:
    """Return the list of field metadata dicts from describe()."""
    sobject = getattr(sf_conn, object_name)
    desc = sobject.describe()
    return desc.get("fields", [])


def get_common_fields(sf_source, sf_target, object_name: str) -> set:
    """
    Return the set of field API names that exist in both orgs.
    """
    source_fields = {f["name"] for f in _describe_fields(sf_source, object_name)}
    target_fields = {f["name"] for f in _describe_fields(sf_target, object_name)}
    return source_fields & target_fields


def classify_fields(sf_source, sf_target, object_name: str, mode: str = "create") -> tuple:
    """
    Determine which fields should be included in the migration and
    identify lookup/master-detail relationships.

    Args:
        mode: "create" (default) filters by createable; "update" filters by updateable.

    Returns:
        (fields: set, lookup_fields: list[dict])

        fields — field names present in both orgs AND marked createable (or updateable
            in update mode) in the target org (excluding system fields).

        lookup_fields — list of dicts for each lookup field:
            {
                "name": "AccountId",
                "referenceTo": "Account",
                "nillable": True
            }
    """
    source_fields_by_name = {f["name"]: f for f in _describe_fields(sf_source, object_name)}
    target_fields_by_name = {f["name"]: f for f in _describe_fields(sf_target, object_name)}

    common_names = set(source_fields_by_name) & set(target_fields_by_name)

    # System fields that are auto-populated by Salesforce on insert;
    # attempting to set them causes errors or is meaningless cross-org.
    SYSTEM_FIELD_BLOCKLIST = {
        "Id",
        "OwnerId",
        "CreatedById",
        "LastModifiedById",
        "CreatedDate",
        "LastModifiedDate",
        "SystemModstamp",
        "LastActivityDate",
        "LastViewedDate",
        "LastReferencedDate",
    }

    creatable_fields = set()
    lookup_fields = []

    for name in common_names:
        target_meta = target_fields_by_name[name]

        # Skip Id — it will be added to the query separately
        if name in SYSTEM_FIELD_BLOCKLIST:
            continue

        # Only include fields the target org allows us to create or update
        capability = "updateable" if mode == "update" else "createable"
        if not target_meta.get(capability, False):
            continue

        creatable_fields.add(name)

        # Identify lookup / master-detail relationships
        ref_to = target_meta.get("referenceTo")
        if ref_to:
            # referenceTo is a list; take the first (most common case)
            lookup_fields.append({
                "name": name,
                "referenceTo": ref_to[0] if isinstance(ref_to, list) else ref_to,
                "nillable": target_meta.get("nillable", True),
            })

    log.info(
        f"[{object_name}] {len(creatable_fields)} {mode}able fields, "
        f"{len(lookup_fields)} lookups identified."
    )

    return creatable_fields, lookup_fields
