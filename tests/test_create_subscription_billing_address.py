"""PolakoClient.create_subscription: the buyer's billing address (FIN-708, rule billing-address-by-server)."""

import pytest

from polako.sdk import CustomerAddress, InvalidArgumentError, RequestValidationError
from tests.factories import make_subscribe_args, make_subscribe_response
from tests.generators import generate_readable_string


def make_address(**overrides) -> CustomerAddress:
    parts = {
        "address": f"Bulevar {generate_readable_string(8)} 12",
        "city": generate_readable_string(7),
        "state": None,
        "zip": "11000",
        "country": "RS",
    }
    parts.update(overrides)
    return CustomerAddress(**parts)


async def create(gateway, client, **overrides):
    gateway.respond(status=201, body=make_subscribe_response())
    async with client:
        return await client.create_subscription(**make_subscribe_args(**overrides))


@pytest.mark.asyncio
async def test_the_address_is_sent_as_billing_address_without_its_none_parts(gateway, subscription_client):
    address = make_address()

    await create(gateway, subscription_client, billing_address=address)

    assert gateway.last_json()["billingAddress"] == {
        "address": address.address,
        "city": address.city,
        "zip": address.zip,
        "country": address.country,
    }


@pytest.mark.asyncio
async def test_a_state_is_sent_when_given(gateway, subscription_client):
    state = generate_readable_string(6)

    await create(gateway, subscription_client, billing_address=make_address(state=state))

    assert gateway.last_json()["billingAddress"]["state"] == state


@pytest.mark.asyncio
async def test_without_an_address_no_billing_address_is_sent(gateway, subscription_client):
    await create(gateway, subscription_client)

    assert "billingAddress" not in gateway.last_json()


@pytest.mark.asyncio
async def test_a_partial_address_is_sent_as_given(gateway, subscription_client):
    """Whether a part is missing is the server's to say: the SDK does not know the company's provider."""
    city = generate_readable_string(7)

    await create(gateway, subscription_client, billing_address=make_address(address=None, zip=None, city=city))

    assert gateway.last_json()["billingAddress"] == {"city": city, "country": "RS"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "billing_address",
    [
        {"address": "Bulevar 1", "city": "Beograd", "zip": "11000", "country": "RS"},
        "Bulevar 1, Beograd",
        make_address(zip=11000),
        make_address(country=["RS"]),
    ],
    ids=["dict", "text", "number-part", "list-part"],
)
async def test_an_address_of_another_type_fails_before_any_request(gateway, subscription_client, billing_address):
    async with subscription_client as client:
        with pytest.raises(InvalidArgumentError, match="billing_address"):
            await client.create_subscription(**make_subscribe_args(billing_address=billing_address))

    assert gateway.requests == []


@pytest.mark.asyncio
async def test_the_server_refusal_is_a_request_validation_error_with_its_code(gateway, sleeps, subscription_client):
    body = {
        "detail": {
            "code": "CUSTOMER_FIELDS_REQUIRED",
            "message": generate_readable_string(20),
            "fields": ["address.zip", "address.country"],
        }
    }
    gateway.respond(status=422, body=body)

    async with subscription_client as client:
        with pytest.raises(RequestValidationError) as exc:
            await client.create_subscription(**make_subscribe_args())

    assert "CUSTOMER_FIELDS_REQUIRED" in str(exc.value.response_body)
    assert "address.zip" in str(exc.value.response_body)
    assert len(gateway.requests) == 1
