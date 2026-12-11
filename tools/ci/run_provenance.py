#!/usr/bin/env python3
"""A checkout's identity is separate from the event, workflow definition and resolved target.

Consumers retain the historical top-level sha/ref fields, using the event only when the caller
did not record an actual checkout.
"""

from collections.abc import Mapping
from typing import Any


def run_provenance(env: Mapping[str, str]) -> dict[str, Any]:
    provenance = {
        "event": {"sha": env.get("GITHUB_SHA") or None, "ref": env.get("GITHUB_REF_NAME") or None},
        "workflow": {"sha": env.get("GITHUB_WORKFLOW_SHA") or None, "ref": env.get("GITHUB_WORKFLOW_REF") or None},
        "resolved": {"sha": env.get("RESOLVED_SHA") or None, "ref": env.get("RESOLVED_REF") or None},
        "checkout": {"sha": env.get("TESTED_SHA") or None, "ref": env.get("TESTED_REF") or None},
    }
    checkout_sha = provenance["checkout"]["sha"]
    return {
        "sha": checkout_sha if checkout_sha is not None else provenance["event"]["sha"],
        # A triggering branch's ref says nothing about another checked-out commit.
        "ref": provenance["checkout"]["ref"] if checkout_sha else provenance["event"]["ref"],
        "provenance": provenance,
    }
