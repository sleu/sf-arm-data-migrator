"""
Salesforce authentication helper.

Uses the Salesforce CLI (sf) to obtain access tokens from orgs
you are already authenticated to. No passwords or security tokens needed.

Required env vars:
    SF_SOURCE_ALIAS   — CLI alias or username for the source org
    SF_TARGET_ALIAS   — CLI alias or username for the target org

Example:
    export SF_SOURCE_ALIAS="my-source-org"
    export SF_TARGET_ALIAS="my-target-org"
    python3 migrate.py
"""

import json
import os
import subprocess

from simple_salesforce.api import Salesforce

def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise EnvironmentError(f"Missing required environment variable: {name}")
    return value


def _get_org_info(alias: str) -> dict:
    """
    Run 'sf org display' for the given alias and return the access token
    and instance URL. Raises RuntimeError if the CLI call fails.
    """
    try:
        result = subprocess.run(
            ["sf", "org", "display", "--target-org", alias, "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
    except FileNotFoundError:
        raise RuntimeError(
            "Salesforce CLI ('sf') not found on PATH. "
            "Install it: https://developer.salesforce.com/tools/salesforcecli"
        )
    except subprocess.CalledProcessError as e:
        raise RuntimeError(
            f"Failed to get org info for '{alias}'. "
            f"Make sure you are authenticated (sf org login web -a {alias}).\n"
            f"stderr: {e.stderr}"
        )

    payload = json.loads(result.stdout)
    org = payload.get("result", {})

    access_token = org.get("accessToken")
    instance_url = org.get("instanceUrl")

    if not access_token or not instance_url:
        raise RuntimeError(
            f"CLI returned incomplete org info for '{alias}'. "
            "Token may have expired — re-authenticate with: "
            f"sf org login web -a {alias}"
        )

    return {"access_token": access_token, "instance_url": instance_url}


def get_connections() -> tuple:
    """
    Return (sf_source, sf_target) — authenticated Salesforce instances
    using access tokens from the Salesforce CLI.
    """
    source_alias = _require_env("SF_SOURCE_ALIAS")
    target_alias = _require_env("SF_TARGET_ALIAS")

    source_info = _get_org_info(source_alias)
    target_info = _get_org_info(target_alias)

    sf_source = Salesforce(
        session_id=source_info["access_token"],
        instance_url=source_info["instance_url"],
    )

    sf_target = Salesforce(
        session_id=target_info["access_token"],
        instance_url=target_info["instance_url"],
    )

    return sf_source, sf_target
