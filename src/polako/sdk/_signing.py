"""The signature of a whole request, sent in two headers."""

import hashlib
import hmac
import time
from typing import Dict, Optional

TIMESTAMP_HEADER = "X-Polako-Timestamp"
SIGNATURE_HEADER = "X-Polako-Signature"

# Indirection so tests can set the time of a request.
_now = time.time


def signature_headers(
    secret_key: str,
    method: str,
    path: str,
    body: bytes,
    idempotency_key: Optional[str] = None,
    timestamp: Optional[int] = None,
) -> Dict[str, str]:
    """
    The headers that sign a request: HMAC-SHA256, keyed with the platform's secret key, over the method, the path, the
    time, the idempotency key and the body, joined with a line feed. The gateway counts the same over what it receives.

    Args:
        secret_key: Secret key of the platform
        method: HTTP method in upper case
        path: Path as requested, without the host and the query
        body: Exactly the bytes that are sent
        idempotency_key: Value of the ``Idempotency-Key`` header; None when the header is not sent
        timestamp: Unix time in whole seconds (default: now)

    Returns:
        ``X-Polako-Timestamp`` and ``X-Polako-Signature``
    """
    moment = str(int(_now()) if timestamp is None else timestamp)
    signed = b"\n".join([method.encode(), path.encode(), moment.encode(), (idempotency_key or "").encode(), body])
    signature = hmac.new(secret_key.encode(), signed, hashlib.sha256).hexdigest()
    return {TIMESTAMP_HEADER: moment, SIGNATURE_HEADER: signature}
