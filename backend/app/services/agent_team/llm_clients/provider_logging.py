"""One log line per provider failure, and nothing else.

Every live provider call in this project failed at import for the life of the
project and said nothing, because these adapters catch broadly and map to a safe
status. The status reached the response; nobody could see it. This module makes
the failure observable without making it leaky.

PRIVACY IS STRUCTURAL, NOT A CONVENTION. `log_provider_failure` accepts only the
five whitelisted scalars below. There is no `**kwargs`, no exception parameter and
no free-text field, so a caller cannot pass a prompt, a response body, an API key,
a holding, an amount, an account identifier or a symbol -- there is no argument
that would carry one. Callers map their exception to a `ProviderFailureCause`
BEFORE calling; the exception itself never crosses this boundary, because provider
SDK errors routinely embed the request body and the request body is the prompt.
"""

from __future__ import annotations

import logging
from typing import Literal

LOGGER_NAME = "app.agent_team.provider"

_LOGGER = logging.getLogger(LOGGER_NAME)

# Closed. The cause answers "which failure was this", which the status alone
# cannot: a missing SDK, a rejected key and a refused call all map to
# provider_unavailable or provider_auth_error and were one silent outcome.
ProviderFailureCause = Literal[
    "sdk_not_installed",
    "api_key_not_configured",
    "provider_rejected_call",
    "empty_content",
    "timeout",
    "output_rejected",
]

_MESSAGE = "agent_team.provider_failure role=%s provider=%s model=%s status=%s cause=%s"


def log_provider_failure(
    *,
    role_name: str,
    provider: str,
    model: str,
    status: str,
    cause: ProviderFailureCause,
) -> None:
    """Emit exactly one line naming the failure class.

    Identity and classification only. Every argument is a closed vocabulary or a
    configured identifier: the role is one of the fixed agent-team roles, the
    provider and model are backend configuration, the status is an approved
    provider status, and the cause is the Literal above.
    """

    _LOGGER.warning(_MESSAGE, role_name, provider, model, status, cause)
