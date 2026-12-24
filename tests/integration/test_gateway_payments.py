"""Payments over real HTTP: every request is signed as a whole, and a refund repeated with its key is made once.

The platform of these tests requires the signature, so a request the SDK signed wrongly would not get through.
"""

import random
import time
from uuid import uuid4

import httpx
import pytest

from polako.sdk import ConflictError, RefundItem
from tests.factories import make_customer_info, make_order_details, make_order_item
from tests.generators import generate_readable_string


@pytest.fixture
def credentials(registered_platform):
    return {"platform_id": registered_platform.platform_id, "secret_key": registered_platform.api_key}


async def open_paid_session(server, client, credentials):
    """A paid order of one item of which several units were bought."""
    order = make_order_details(items=[make_order_item(quantity=random.randint(3, 9))])
    opened = await client.create_order(order, make_customer_info(), **credentials)
    server.pay(opened.paymentSessionId)
    return order, opened.paymentSessionId


async def one_unit(client, session_id, credentials):
    status = await client.check_order_status(session_id, **credentials)
    return [RefundItem(item_id=status.items[0].id, refund_quantity=1)]


async def send_again(server, received, body=None, drop=()):
    """The request as it was received, sent by somebody who saw it on the way."""
    headers = {name: value for name, value in received.headers.items() if name.lower() not in ("content-length", *drop)}
    async with httpx.AsyncClient() as http:
        return await http.request(
            received.method, server.base_url + received.path, content=body or received.body, headers=headers
        )


@pytest.mark.asyncio
async def test_open_pay_read_and_refund(gateway_server, merchant_client, credentials):
    async with merchant_client as client:
        order, session_id = await open_paid_session(gateway_server, client, credentials)
        paid = await client.check_order_status(session_id, **credentials)
        refund = await client.refund_session(session_id, reason=generate_readable_string(20), **credentials)
        after = await client.check_order_status(session_id, **credentials)

    assert (paid.status, paid.client_order_id, paid.refundable) == ("completed", order.order_id, float(order.total))
    assert paid.items[0].tax_schema == order.items[0].tax
    assert (refund.refund_status, refund.refund_amount) == ("completed", float(order.total))
    assert (after.status, after.items[0].refunded_quantity) == ("refunded", order.items[0].quantity)


@pytest.mark.asyncio
async def test_a_refund_repeated_with_its_key_is_made_once(gateway_server, merchant_client, credentials):
    key, reason = uuid4(), generate_readable_string(20)
    async with merchant_client as client:
        order, session_id = await open_paid_session(gateway_server, client, credentials)
        items = await one_unit(client, session_id, credentials)

        first = await client.refund_session(session_id, reason=reason, refund_items=items, idempotency_key=key, **credentials)
        again = await client.refund_session(session_id, reason=reason, refund_items=items, idempotency_key=key, **credentials)
        after = await client.check_order_status(session_id, **credentials)

    assert again.refund_transaction_id == first.refund_transaction_id
    assert after.items[0].refunded_quantity == 1
    assert after.refundable == float(order.total - order.items[0].price)


@pytest.mark.asyncio
async def test_refunds_without_a_key_of_the_merchant_are_separate(gateway_server, merchant_client, credentials):
    reason = generate_readable_string(20)
    async with merchant_client as client:
        _, session_id = await open_paid_session(gateway_server, client, credentials)
        items = await one_unit(client, session_id, credentials)
        for _ in range(2):
            await client.refund_session(session_id, reason=reason, refund_items=items, **credentials)
        after = await client.check_order_status(session_id, **credentials)

    assert after.items[0].refunded_quantity == 2


@pytest.mark.asyncio
async def test_a_key_used_for_another_refund_is_refused(gateway_server, merchant_client, credentials):
    key, reason = uuid4(), generate_readable_string(20)
    async with merchant_client as client:
        _, session_id = await open_paid_session(gateway_server, client, credentials)
        items = await one_unit(client, session_id, credentials)
        await client.refund_session(session_id, reason=reason, refund_items=items, idempotency_key=key, **credentials)
        with pytest.raises(ConflictError) as refused:
            await client.refund_session(session_id, reason=reason, idempotency_key=key, **credentials)
        after = await client.check_order_status(session_id, **credentials)

    assert "IDEMPOTENCY_KEY_REUSED" in str(refused.value.response_body)
    assert after.items[0].refunded_quantity == 1


@pytest.mark.asyncio
async def test_a_captured_refund_cannot_be_changed_and_its_repeat_moves_no_money(gateway_server, merchant_client, credentials):
    reason = generate_readable_string(20)
    async with merchant_client as client:
        _, session_id = await open_paid_session(gateway_server, client, credentials)
        items = await one_unit(client, session_id, credentials)
        made = await client.refund_session(session_id, reason=reason, refund_items=items, **credentials)
        captured = gateway_server.received_requests[-1]

        repeated = await send_again(gateway_server, captured)
        changed = await send_again(gateway_server, captured, body=captured.body.replace(reason.encode(), reason[::-1].encode()))
        unsigned = await send_again(gateway_server, captured, drop=("x-polako-signature",))
        gateway_server.wall_clock = lambda: time.time() + 601
        late = await send_again(gateway_server, captured)
        gateway_server.wall_clock = time.time
        after = await client.check_order_status(session_id, **credentials)

    assert repeated.json()["refund_transaction_id"] == made.refund_transaction_id
    assert [(r.status_code, r.json()["detail"]["code"]) for r in (changed, unsigned, late)] == [
        (401, "REQUEST_SIGNATURE_INVALID"),
        (401, "REQUEST_SIGNATURE_REQUIRED"),
        (401, "REQUEST_SIGNATURE_EXPIRED"),
    ]
    assert after.items[0].refunded_quantity == 1
