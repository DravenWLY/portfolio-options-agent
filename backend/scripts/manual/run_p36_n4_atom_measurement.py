#!/usr/bin/env python3
"""Run the synthetic N4 measurement corpus without creating report artifacts.

This script defaults to a metadata-only dry run. ``--execute`` remains local
fake-provider only unless the separate ``--provider=gemini`` selection is set.
"""

from __future__ import annotations

import argparse
import json

from app.services.agent_team.llm_clients.contracts import LLMProviderResponse
from app.services.agent_team.measurement.n4_atom_measurement import (
    N4MeasurementExecutionContext,
    build_synthetic_n4_cases,
    build_n4_measurement_run_metadata,
    run_n4_atom_measurement,
    select_n4_measurement_provider,
    serialize_n4_measurement_records,
    synthetic_response_for_measurement_request,
    teardown_n4_measurement_provider,
)


class _SyntheticMeasurementProvider:
    provider_name = "n4-measurement-fake"
    model = "n4-measurement-fake-v1"

    def complete(self, request):
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=request.role_name,
            status="ok",
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=synthetic_response_for_measurement_request(request),
            is_mock=True,
            finish_reason="stop",
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true", help="Run the local fake-provider batch.")
    parser.add_argument("--provider", choices=("fake", "gemini"), default="fake")
    parser.add_argument("--partition", choices=("development", "sealed"))
    args = parser.parse_args(argv)
    cases = build_synthetic_n4_cases()
    context = N4MeasurementExecutionContext()
    # Validate containment and the fixed cap before resolving any configured provider.
    build_n4_measurement_run_metadata(
        provider_selection=args.provider,
        execution_enabled=args.execute,
        provider_resolved=False,
        case_count=len(cases),
        execution_context=context,
    )
    provider = None
    try:
        if args.execute:
            provider = select_n4_measurement_provider(
                args.provider,
                fake_provider=_SyntheticMeasurementProvider(),
                gemini_provider_resolver=_configured_gemini_provider,
            )
        metadata = build_n4_measurement_run_metadata(
            provider_selection=args.provider,
            execution_enabled=args.execute,
            provider_resolved=provider is not None,
            case_count=len(cases),
            execution_context=context,
        )
        records = run_n4_atom_measurement(
            cases,
            provider=provider,
            execute=args.execute,
            execution_context=context,
        )
        print(
            json.dumps(
                {
                    "run_metadata": metadata.as_dict(),
                    "records": json.loads(serialize_n4_measurement_records(records, corpus_partition=args.partition)),
                },
                sort_keys=True,
                separators=(",", ":"),
            )
        )
    finally:
        teardown_n4_measurement_provider(provider)
    return 0


def _configured_gemini_provider():
    """Resolve Gemini only after explicit operator selection; never print credentials."""

    from app.services.agent_team.llm_clients.factory import resolve_llm_provider_from_env

    resolution = resolve_llm_provider_from_env()
    if not resolution.available or resolution.provider is None or resolution.provider_name != "google":
        raise ValueError("explicit Gemini measurement provider is unavailable")
    return resolution.provider


if __name__ == "__main__":
    raise SystemExit(main())
