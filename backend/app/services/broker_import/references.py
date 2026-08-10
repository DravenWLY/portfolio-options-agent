"""Pure backend-owned references shared by broker-facing projections and commands."""

import hashlib


def opaque_account_reference(value: object) -> str:
    """Return the stable opaque account reference used by removal/admission."""

    digest = hashlib.blake2s(str(value).encode("utf-8"), digest_size=10).hexdigest()
    return f"acctref_{digest}"
