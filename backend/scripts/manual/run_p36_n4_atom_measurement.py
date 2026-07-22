#!/usr/bin/env python3
"""Run the synthetic N4 measurement corpus without creating report artifacts.

This script defaults to a metadata-only dry run. ``--execute`` currently uses
only its local fake provider; a real provider adapter is intentionally outside
this offline slice.
"""

from __future__ import annotations

import argparse
import json

from app.services.agent_team.llm_clients.contracts import LLMProviderResponse
from app.services.agent_team.measurement.n4_atom_measurement import (
    build_synthetic_n4_cases,
    run_n4_atom_measurement,
    serialize_n4_measurement_records,
    synthetic_response_for_measurement_request,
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
    parser.add_argument("--partition", choices=("development", "sealed"))
    args = parser.parse_args(argv)
    cases = build_synthetic_n4_cases()
    provider = _SyntheticMeasurementProvider() if args.execute else None
    records = run_n4_atom_measurement(cases, provider=provider, execute=args.execute)
    print(serialize_n4_measurement_records(records, corpus_partition=args.partition))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
