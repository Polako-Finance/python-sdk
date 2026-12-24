"""The ``Idempotency-Key`` of a refund: always sent, and the SDK never repeats the refund by itself."""

from uuid import UUID, uuid4

import httpx
import pytest

from polako.sdk import HttpClientError, InvalidHeaderValueError
from tests.factories import (
    make_idempotency_key,
    make_refund_item,
    make_refund_response,
    make_subscribe_args,
    make_subscribe_response,
)
from tests.generators import generate_random_int, generate_readable_string, generate_retryable_status

KEY = "Idempotency-Key"


async def refund(client, platform, **kwargs):
    reason = generate_readable_string(20)
    return await client.refund_session(uuid4(), platform.platform_id, platform.secret_key, reason, **kwargs)


@pytest.mark.asyncio
async def test_each_refund_without_a_key_gets_a_new_one(client, gateway, platform):
    gateway.respond(body=make_refund_response())

    async with client:
        await refund(client, platform)
        await refund(client, platform)

    first, second = (request.headers[KEY] for request in gateway.requests)
    assert first != second
    assert [str(UUID(key)) for key in (first, second)] == [first, second]


@pytest.mark.asyncio
@pytest.mark.parametrize("key", [generate_readable_string(30), f"refund {uuid4()}", uuid4()], ids=["text", "space", "uuid"])
async def test_the_merchants_key_is_sent_as_it_is(client, gateway, platform, key):
    gateway.respond(body=make_refund_response())

    async with client:
        await refund(client, platform, idempotency_key=key)

    assert gateway.last.headers[KEY] == str(key)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "key",
    [
        "",
        "   ",
        "ключ-" + generate_readable_string(8),
        generate_random_int(),
        generate_readable_string(8) + " ",
        "\n" + generate_readable_string(8),
        generate_readable_string(4) + "\t" + generate_readable_string(4),
    ],
    ids=["empty", "blank", "not_ascii", "int", "space_at_the_end", "newline_at_the_start", "tab_inside"],
)
async def test_a_key_that_cannot_be_sent_is_refused_before_any_request(client, gateway, platform, key):
    async with client:
        with pytest.raises(InvalidHeaderValueError, match="idempotency_key"):
            await refund(client, platform, idempotency_key=key)

    assert gateway.requests == []


FAILURES = {
    **{str(status): {"status": status} for status in (429, 500, 502, 503, 504)},
    "cut": httpx.ReadError(""),
    "refused": httpx.ConnectError(""),
    "timeout": httpx.ReadTimeout(""),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", FAILURES.values(), ids=FAILURES.keys())
@pytest.mark.parametrize("own_key", [True, False], ids=["own_key", "generated_key"])
async def test_a_failed_refund_is_not_repeated(client, gateway, platform, sleeps, failure, own_key):
    gateway.sequence(failure, {"body": make_refund_response()})
    kwargs = {"idempotency_key": make_idempotency_key()} if own_key else {}

    async with client:
        with pytest.raises(HttpClientError):
            await refund(client, platform, **kwargs)

    assert len(gateway.requests) == 1
    assert sleeps == []


@pytest.mark.asyncio
async def test_the_five_positional_arguments_still_work(client, gateway, platform):
    item, reason = make_refund_item(), generate_readable_string(20)
    gateway.respond(body=make_refund_response())

    async with client:
        await client.refund_session(uuid4(), platform.platform_id, platform.secret_key, reason, [item])

    assert gateway.last_json()["reason"] == reason
    assert gateway.last_json()["refund_items"] == [item.to_dict()]


@pytest.mark.asyncio
async def test_creating_a_subscription_is_still_repeated_with_the_same_key(subscription_client, gateway, sleeps):
    key = make_idempotency_key()
    gateway.sequence({"status": generate_retryable_status()}, {"status": 201, "body": make_subscribe_response()})

    async with subscription_client:
        await subscription_client.create_subscription(**make_subscribe_args(), idempotency_key=key)

    assert [request.headers[KEY] for request in gateway.requests] == [key, key]
    assert len(sleeps) == 1
