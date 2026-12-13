"""Shared publisher/Claude adapter conformance enabled when PR #6 is present."""
import asyncio
from dataclasses import replace
from uuid import uuid4

import pytest

from dispatch_contract import (DispatchSpec, ExternalRef, ReconciliationStatus,
                               SubmissionUncertain, spec_digest)
from github_dispatch import SpecPublisher


def test_published_v1_document_recovers_a_lost_claude_acknowledgement():
    adapter_module = pytest.importorskip("claude_trigger")
    fixtures = pytest.importorskip("test_claude_trigger")
    repository = fixtures.SimGitHub()
    task, attempt = str(uuid4()), str(uuid4())
    spec = DispatchSpec(task, attempt, "example/demo", fixtures.TARGET, "main", "a" * 40,
                        f"claude/agentrelay-{task}", None, "", "Update the module.",
                        ("src/module.py",), (), ("Module works",), ("Run tests",), "claude")
    spec = replace(spec, spec_digest=spec_digest(spec))
    publisher = SpecPublisher(repository, fixtures.DISPATCH, "main")
    adapter = adapter_module.ClaudeTriggerAdapter(
        adapter_module.ClaudeTriggerConfig(fixtures.DISPATCH, fixtures.APP, frozenset({fixtures.TARGET})),
        repository,
    )

    async def exercise():
        published = replace(spec, spec_sha=await publisher.publish(spec))
        repository.fail("create_pull", "lose")
        with pytest.raises(SubmissionUncertain):
            await adapter.submit(published)
        result = await adapter.reconcile(published, None)
        assert result.status is ReconciliationStatus.FOUND
        assert result.reference == ExternalRef("github_dispatch_pr", f"{fixtures.DISPATCH}:1")
        assert repository.calls.count("create_pull") == 1

    asyncio.run(exercise())
