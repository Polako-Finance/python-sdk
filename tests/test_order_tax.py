"""The tax rate of an item reaches the gateway under the name the gateway reads, ``tax_schema``: a field with another
name is ignored without an error, and the fiscal receipt is made with the default rate."""

import json
from typing import get_args

import pytest

from polako.sdk import OrderItem
from polako.sdk._constants import TAX_SCHEMAS, TTaxSchema
from tests.factories import make_customer_info, make_order_details, make_order_item, make_session_info_response

# Pinned on purpose: the rates the gateway takes (`TaxSchemaType` there).
GATEWAY_RATES = {"VAT", "Reduced_VAT", "VAT_Exempt", "Non_VAT", "No_VAT"}


def test_an_item_takes_every_rate_the_gateway_takes():
    for tax in GATEWAY_RATES:
        make_order_item(tax=tax).validate()

    assert TAX_SCHEMAS == set(get_args(TTaxSchema)) == GATEWAY_RATES


async def items_sent(client, gateway, platform, *items):
    gateway.respond(body=make_session_info_response())
    async with client:
        order = make_order_details(items=list(items))
        await client.create_order(order, make_customer_info(), platform.platform_id, platform.secret_key)
    return json.loads(gateway.last.content)["items"]


@pytest.mark.asyncio
@pytest.mark.parametrize("tax", [*sorted(TAX_SCHEMAS), None])
async def test_the_rate_of_an_item_is_sent_as_tax_schema(client, gateway, platform, tax):
    [sent] = await items_sent(client, gateway, platform, make_order_item(tax=tax))

    assert sent["tax_schema"] == tax
    assert "tax" not in sent


@pytest.mark.asyncio
async def test_every_item_keeps_its_own_rate_and_the_rest_of_its_fields(client, gateway, platform):
    items = [make_order_item(tax=tax) for tax in sorted(TAX_SCHEMAS)]

    sent = await items_sent(client, gateway, platform, *items)

    assert [s["tax_schema"] for s in sent] == [i.tax for i in items]
    assert [(s["code"], s["name"], s["description"], s["quantity"]) for s in sent] == [
        (i.code, i.name, i.description, i.quantity) for i in items
    ]


def test_an_item_is_still_written_and_read_with_its_own_field_names():
    item = make_order_item()

    assert item.to_dict()["tax"] == item.tax
    assert OrderItem.from_dict(item.to_dict()) == item
