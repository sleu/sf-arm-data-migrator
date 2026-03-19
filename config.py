# ── Objects to migrate (in dependency order) ──────────────────────────────────
# Add objects in the order they should be migrated.
OBJECTS_TO_MIGRATE = [
    
    # {"name": "Account", "where": ""},
    # {"name": "Contact", "where": ""},
    # {"name": "Opportunity", "where": ""},
    # Parent objects must appear before children that reference them.
    # {"name": "ProductCatalog", "where": "", "update_existing": True},
    # {"name": "ProductCategory", "where": "", "update_existing": True},
    # {"name": "UnitOfMeasure", "where": "", "update_existing": True},
    # {"name": "AttributeCategory", "where": "", "update_existing": True},
    # {"name": "AttributePicklist", "where": "", "generated_fields": {"Code": "code{:02d}"}, "update_existing": True},
    # {"name": "AttributePicklistValue", "where": "", "update_existing": True},
    # {"name": "AttributeDefinition", "where": "", "update_existing": True},
    # {"name": "AttributeCategoryAttribute", "where": "", "update_existing": True},
    # {"name": "ProductClassification", "where": "", "update_existing": True},
    # {"name": "ProductClassificationAttr", "where": "", "update_existing": True},
    # {"name": "ProductSellingModel", "where": "", "on_duplicate_use_existing": ["SellingModelType", "PricingTerm", "PricingTermUnit"], "update_existing": True},
    # {"name": "Product2", "where": "", "update_existing": True},
    # {"name": "CostBook", "where": ""}, no data
    # {"name": "CostBookEntry", "where": ""}, no data
    # {"name": "Pricebook2", "where": "IsStandard = false", "update_existing": True},
    # {"name": "ProductSellingModelOption", "where": "", "update_existing": True},
    # {"name": "PricebookEntry", "where": "Pricebook2.IsStandard = true", "update_existing": True},
    # {"name": "PricebookEntry", "where": "Pricebook2.IsStandard = false", "update_existing": True},
    # {"name": "ProductCategoryProduct", "where": "", "update_existing": True},
    # {"name": "ProductAttributeDefinition", "where": "", "update_existing": True},
    # {"name": "AttrPicklistExcludedValue", "where": ""}, unable to deploy
    # {"name": "Rate_Card_Product__c", "where": "", "update_existing": True},
    # {"name": "Rate_Card_Master_Rates__c", "where": "", "update_existing": True},
    # {"name": "Rate_Card_Junction__c", "where": "", "update_existing": True},
    # {"name": "PriceAdjustmentSchedule", "where": "", "update_existing": True},
    # {"name": "AttributeBasedAdjRule", "where": "", "update_existing": True},
    # {"name": "AttributeBasedAdjustment", "where": "", "update_existing": True, "use_serial": True, "on_duplicate_use_existing": ["AttributeBasedAdjRuleId", "ProductId", "ProductSellingModelId", "PriceAdjustmentScheduleId", "EffectiveFrom", "EffectiveTo"]},
    # {"name": "AttributeAdjustmentCondition", "where": "", "update_existing": True}
]

# ── Global settings ───────────────────────────────────────────────────────────
MIGRATION_SETTINGS = {
    "batch_size": 200,                # records per Bulk API batch
    "remap_lookups": True,            # remap lookup/master-detail IDs
    "resume_from_checkpoint": True,   # reload id_mappings.json if present
}

# ── Pre-mapped objects (already exist in both orgs) ───────────────────────────
# These are queried in both orgs and matched by a natural key so that lookup
# fields pointing to them get correctly remapped without migrating the records.
#
#   name       — API name of the SObject
#   match_key  — field used to match source ↔ target records (must be unique)
#   where      — optional WHERE clause to narrow the query
#
PRE_MAPPED_OBJECTS = [
    {"name": "RecordType",  "match_key": "DeveloperName", "where": ""},
    # {"name": "User",        "match_key": "Username",      "where": "IsActive = true"},
    {"name": "Profile",     "match_key": "Name",          "where": ""},
    {"name": "Pricebook2",  "match_key": "Name",          "where": "IsStandard = true"},
    # {"name": "Organization", "match_key": "Name", "where": ""},
    # {"name": "CurrencyType", "match_key": "IsoCode", "where": ""},
]
