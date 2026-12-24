"""What the gateway learns about the SDK, and the answers' fields that an older gateway does not send."""

import random
from uuid import uuid4

import pytest

from polako.sdk import OrderStatusItem, OrderStatusResponse, RefundResponse, __version__
from polako.sdk._constants import TAX_SCHEMAS
from tests.factories import (
    make_order_status_response,
    make_refund_response,
    make_session_details_response,
    make_subscribe_args,
    make_subscribe_response,
)
from tests.generators import generate_random_int, generate_readable_string


async def read_status(client, platform) -> OrderStatusResponse:
    async with client:
        return await client.check_order_status(uuid4(), platform.platform_id, platform.secret_key)


async def refund(client, platform) -> RefundResponse:
    reason = generate_readable_string(20)
    async with client:
        return await client.refund_session(uuid4(), platform.platform_id, platform.secret_key, reason)


@pytest.mark.asyncio
async def test_every_request_names_the_sdk_and_its_version(subscription_client, gateway, platform):
    client = subscription_client
    gateway.sequence(
        {"body": make_order_status_response()},
        {"body": make_session_details_response()},
        {"status": 201, "body": make_subscribe_response()},
    )

    async with client:
        await client.check_order_status(uuid4(), platform.platform_id, platform.secret_key)
        await client.get_session_details(uuid4())
        await client.create_subscription(**make_subscribe_args())

    assert [r.headers["User-Agent"] for r in gateway.requests] == [f"polako-finance-python/{__version__}"] * 3


@pytest.mark.asyncio
async def test_the_status_carries_the_tax_and_the_receipt_type(client, gateway, platform):
    tax_schema, tax = random.choice(sorted(TAX_SCHEMAS)), float(random.randint(0, 20))
    fiscal_type = generate_readable_string(8)
    body = make_order_status_response(fiscal_type=fiscal_type)
    body["items"][0].update(tax_schema=tax_schema, tax=tax)
    gateway.respond(body=body)

    status = await read_status(client, platform)

    assert status.fiscal_type == fiscal_type
    assert (status.items[0].tax_schema, status.items[0].tax) == (tax_schema, tax)


@pytest.mark.asyncio
async def test_the_status_of_an_older_gateway_has_none_of_them(client, gateway, platform):
    gateway.respond(body=make_order_status_response())

    status = await read_status(client, platform)

    assert (status.fiscal_type, status.items[0].tax_schema, status.items[0].tax) == (None, None, None)


@pytest.mark.asyncio
@pytest.mark.parametrize(("http_status", "refund_status"), [(200, "completed"), (202, "pending")])
async def test_a_refund_says_whether_it_is_done(client, gateway, platform, http_status, refund_status):
    gateway.respond(status=http_status, body=make_refund_response(refund_status=refund_status))

    assert (await refund(client, platform)).refund_status == refund_status


@pytest.mark.asyncio
async def test_a_refund_of_an_older_gateway_does_not_say_it(client, gateway, platform):
    gateway.respond(body=make_refund_response())

    assert (await refund(client, platform)).refund_status is None


@pytest.mark.parametrize(
    ("model", "count", "last"),
    [
        (OrderStatusItem, 6, "client_item_id"),
        (OrderStatusResponse, 13, "fiscal_receipt_url"),
        (RefundResponse, 10, "fiscal_receipt_url"),
    ],
)
def test_the_earlier_positional_arguments_keep_their_places(model, count, last):
    values = [generate_random_int() for _ in range(count)]

    made = model(*values)

    assert list(vars(made).values())[:count] == values
    assert getattr(made, last) == values[-1]
