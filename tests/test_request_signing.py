"""The signature of a whole request: ``X-Polako-Timestamp`` and ``X-Polako-Signature``."""

import hashlib
import hmac
import logging
import random
import time
from uuid import uuid4

import httpx
import pytest

from polako.sdk import HttpClientError
from tests.factories import (
    make_customer_info,
    make_init_customer_info,
    make_order_details,
    make_order_item,
    make_order_status_response,
    make_payment_url_response,
    make_refund_item,
    make_refund_response,
    make_session_details_response,
    make_session_info_response,
    make_subscribe_args,
    make_subscribe_response,
    make_subscription_detail_payload,
    make_subscription_page_payload,
    sign,
)
from tests.generators import generate_readable_string

TIMESTAMP = "X-Polako-Timestamp"
SIGNATURE = "X-Polako-Signature"

# The published examples. Pinned on purpose: the gateway checks itself against the same values.
EXAMPLE = {
    "secret_key": "test-platform-key",
    "method": "POST",
    "path": "/v1/session/9b2de1d4-5a77-4e0c-8f39-2f5f0c7f6a20/refund/signed",
    "timestamp": 1798113600,
    "body": (
        b'{"platform_id": "3f0c1b52-6d0e-4c55-9a51-0f6f4a1f7c11", '
        b'"session_id": "9b2de1d4-5a77-4e0c-8f39-2f5f0c7f6a20", '
        b'"is_full_refund": true, "reason": "Customer request", "signature": "00"}'
    ),
}
EXAMPLE_KEY = "5c1f0f0e-7f0b-4d53-8a0e-0f3f1f0d9e11"
SIGNED_WITH_KEY = "4f393e3af676e72cdc491c868ac00c2702b52913b4fb388618e0c84ca393ff79"
SIGNED_WITHOUT_KEY = "26fb44af2c0dbc4b385de93e2409698de091a9136cda4a7962acae853b03fa74"

NAMES = ("Кофе у Елены", "Čaj za poneti", "Coffee \N{HOT BEVERAGE}\N{VARIATION SELECTOR-16} \N{PARTY POPPER}")


def expected_signature(request: httpx.Request, secret_key: str) -> str:
    """Counted from what arrived, with the format written out by hand."""
    parts = [
        request.method.encode(),
        request.url.raw_path,
        request.headers[TIMESTAMP].encode(),
        request.headers.get("Idempotency-Key", "").encode(),
        request.content,
    ]
    return hmac.new(secret_key.encode(), b"\n".join(parts), hashlib.sha256).hexdigest()


async def call_create_order(client, platform, text):
    order = make_order_details(items=[make_order_item(name=text, description=text)])
    await client.create_order(order, make_customer_info(first_name=text), platform.platform_id, platform.secret_key)
    return f"{order.order_id}|{order.total:.2f}|{order.currency}"


async def call_check_order_status(client, platform, text):
    session_id = uuid4()
    await client.check_order_status(session_id, platform.platform_id, platform.secret_key)
    return f"status|{session_id}|{platform.platform_id}"


async def call_refund_session(client, platform, text):
    session_id = uuid4()
    items = random.choice((None, [make_refund_item()]))
    await client.refund_session(session_id, platform.platform_id, platform.secret_key, text, items)
    return f"refund|{session_id}|{platform.platform_id}"


# Each call returns the text that the old ``signature`` field of its body is made over.
SIGNED_CALLS = {
    "create_order": (call_create_order, make_session_info_response),
    "check_order_status": (call_check_order_status, make_order_status_response),
    "refund_session": (call_refund_session, make_refund_response),
}
signed_calls = pytest.mark.parametrize(("call", "answer"), SIGNED_CALLS.values(), ids=SIGNED_CALLS.keys())


@pytest.mark.parametrize(
    ("idempotency_key", "signature"),
    [(EXAMPLE_KEY, SIGNED_WITH_KEY), (None, SIGNED_WITHOUT_KEY)],
    ids=["with_key", "without_key"],
)
def test_the_published_examples(idempotency_key, signature):
    from polako.sdk._signing import signature_headers

    headers = signature_headers(**EXAMPLE, idempotency_key=idempotency_key)

    assert headers == {TIMESTAMP: str(EXAMPLE["timestamp"]), SIGNATURE: signature}


@pytest.mark.asyncio
@signed_calls
@pytest.mark.parametrize("text", [generate_readable_string(20), *NAMES], ids=["ascii", "cyrillic", "latin", "emoji"])
async def test_the_signature_matches_the_request_that_arrived(client, gateway, platform, call, answer, text):
    gateway.respond(body=answer())

    async with client:
        await call(client, platform, text)

    assert abs(int(gateway.last.headers[TIMESTAMP]) - time.time()) < 5
    assert gateway.last.headers[SIGNATURE] == expected_signature(gateway.last, platform.secret_key)


@pytest.mark.asyncio
@signed_calls
async def test_the_signature_in_the_body_stays(client, gateway, platform, call, answer):
    gateway.respond(body=answer())

    async with client:
        source = await call(client, platform, generate_readable_string(20))

    assert gateway.last_json()["signature"] == sign(source, platform.secret_key)


@pytest.mark.asyncio
async def test_other_calls_are_not_signed(subscription_client, gateway):
    client = subscription_client
    subscription_id = uuid4()
    gateway.sequence(
        {"body": make_session_details_response()},
        {"body": make_payment_url_response()},
        {"status": 201, "body": make_subscribe_response()},
        {"body": make_subscription_detail_payload()},
        {"body": make_subscription_page_payload()},
        {"body": {}},
    )

    async with client:
        await client.get_session_details(uuid4())
        await client.get_payment_url(uuid4(), uuid4(), make_init_customer_info(), "en", True)
        await client.create_subscription(**make_subscribe_args())
        await client.get_subscription(subscription_id)
        await client.list_subscriptions()
        await client.pause_subscription(subscription_id)
        await client.resume_subscription(subscription_id)
        await client.cancel_subscription(subscription_id)

    assert len(gateway.requests) == 8
    assert [name for request in gateway.requests for name in request.headers if name.startswith("x-polako")] == []


@pytest.mark.asyncio
@signed_calls
async def test_each_call_is_signed_with_its_own_time(client, gateway, platform, monkeypatch, call, answer):
    gateway.respond(body=answer())
    first = random.randint(1_700_000_000, 1_800_000_000)
    moments = [first + random.random(), first + random.randint(1, 10_000) + random.random()]

    async with client:
        for moment in moments:
            monkeypatch.setattr("polako.sdk._signing._now", lambda moment=moment: moment)
            await call(client, platform, generate_readable_string(20))

    assert [request.headers[TIMESTAMP] for request in gateway.requests] == [str(int(moment)) for moment in moments]


@pytest.mark.asyncio
@signed_calls
@pytest.mark.parametrize("failure", [401, 500, "network"])
async def test_a_failure_shows_neither_the_key_nor_a_signature(client, gateway, platform, caplog, call, answer, failure):
    if failure == "network":
        gateway.fail(httpx.ConnectError(generate_readable_string(12)))
    else:
        gateway.respond(status=failure, body={"detail": generate_readable_string(12)})

    with caplog.at_level(logging.DEBUG):
        async with client:
            with pytest.raises(HttpClientError) as caught:
                await call(client, platform, generate_readable_string(20))

    shown = [caplog.text]
    error = caught.value
    while error is not None:
        shown += [str(error), repr(error)]
        error = error.__cause__
    secrets = [platform.secret_key, gateway.last.headers[SIGNATURE], gateway.last_json()["signature"]]
    assert [secret for secret in secrets if any(secret in text for text in shown)] == []
