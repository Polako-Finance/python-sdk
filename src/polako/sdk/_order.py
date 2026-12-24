"""Data models for orders, customers, and payment callbacks."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from polako.sdk._constants import CURRENCIES, LANGUAGES, TAX_SCHEMAS, TCurrency, TLanguage, TTaxSchema
from polako.sdk._decoding import parse_moment
from polako.sdk._exceptions import InvalidArgumentError
from polako.sdk._serializable import Serializable


@dataclass
class OrderItem(Serializable):
    """
    Represents a single item in an order.

    Attributes:
        code: Optional item code/SKU
        name: Item name (required)
        description: Optional item description
        price: Item price (must be positive)
        quantity: Item quantity (must be positive integer)
        tax: Optional tax schema (VAT, Reduced_VAT, VAT_Exempt, Non_VAT or No_VAT); sent to the gateway as `tax_schema`
    """

    code: Optional[str]
    name: str
    description: Optional[str]
    price: Decimal
    quantity: int
    tax: Optional[TTaxSchema] = field(metadata={"alias": "tax_schema"})

    def validate(self) -> None:
        """
        Validate order item fields.

        Raises:
            InvalidArgumentError: If any field validation fails
        """
        if not self.name:
            raise InvalidArgumentError("'name' is required")

        if self.price <= 0:
            raise InvalidArgumentError("'price' must be positive")

        if not isinstance(self.quantity, int) or self.quantity <= 0:
            raise InvalidArgumentError("'quantity' must be a positive integer")

        if self.tax is not None and self.tax not in TAX_SCHEMAS:
            raise InvalidArgumentError(f"invalid 'tax' value '{self.tax}', must be one of {TAX_SCHEMAS}")


@dataclass
class OrderDetails(Serializable):
    """
    Represents order details for payment processing.

    Attributes:
        currency: Optional currency code (defaults to RSD if not specified)
        language: Optional language code (sr, en, or ru)
        order_id: Optional order identifier
        items: List of order items (must not be empty)
        total: Total order amount (must be positive)
    """

    currency: Optional[TCurrency]
    language: Optional[TLanguage]
    order_id: Optional[str]
    items: List[OrderItem]
    total: Decimal

    def validate(self) -> None:
        """
        Validate order details and all items.

        Raises:
            InvalidArgumentError: If any field validation fails
        """
        if not self.items or len(self.items) <= 0:
            raise InvalidArgumentError("'items' cannot be empty")

        if self.total <= 0:
            raise InvalidArgumentError("'total' must be positive")

        if self.currency is not None and self.currency not in CURRENCIES:
            raise InvalidArgumentError(f"invalid 'currency' value '{self.currency}', must be one of {CURRENCIES}")

        if self.language is not None and self.language not in LANGUAGES:
            raise InvalidArgumentError(f"invalid 'language' value '{self.language}', must be one of {LANGUAGES}")

        for item in self.items:
            item.validate()


@dataclass
class CustomerAddress(Serializable):
    """
    Customer address information.

    Attributes:
        address: Street address
        city: City name
        state: State or province
        zip: Postal/ZIP code
        country: Two-letter country code, e.g. ``RS`` for Serbia
    """

    address: Optional[str]
    city: Optional[str]
    state: Optional[str]
    zip: Optional[str]
    country: Optional[str]


@dataclass
class CustomerInfo(Serializable):
    """
    Customer information for payment processing.

    Attributes:
        first_name: Customer's first name
        last_name: Customer's last name
        email: Customer's email address
        phone: Customer's phone number
        address: Customer's address details
    """

    first_name: Optional[str]
    last_name: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    address: Optional[CustomerAddress]


@dataclass
class SessionInfo(Serializable):
    """
    Payment session information returned after order creation.

    Attributes:
        paymentSessionId: Unique payment session identifier
        paymentPageUrl: URL to redirect customer for payment
        expiresAt: Session expiration timestamp
    """

    paymentSessionId: str
    paymentPageUrl: str
    expiresAt: str


@dataclass
class RefundedItem(Serializable):
    """
    An item included in a refund callback.

    Attributes:
        code: Client-provided item code/SKU (may be None if not provided during refund)
        qty: Number of units refunded
    """

    code: Optional[str]
    qty: int


@dataclass
class MerchantInfo(Serializable):
    """
    Merchant information included in payment callbacks.

    Attributes:
        name: Merchant legal name
        pib: Merchant tax identification number (PIB)
        address: Merchant address
    """

    name: Optional[str] = None
    pib: Optional[str] = None
    address: Optional[str] = None


@dataclass
class PaymentCallback:
    """
    Parsed payment callback data from the gateway.

    Supports both generic (legacy) and generic_signed (schema 1.1) callback formats.

    Attributes:
        order_id: Order identifier
        total: Payment total amount
        currency: Currency code
        success: Whether payment was successful
        tx_id: Transaction identifier
        tx_meta: Additional transaction metadata
        datetime: Payment timestamp. Schema 1.1 gives a timezone-aware value (UTC when the gateway sends no zone). The
            legacy format carries only the minute and no zone, so its value is naive: do not compare the two kinds with
            each other or with an aware time without handling that
        callback_type: Callback type — "payment" or "refund" (schema 1.1 only)
        session_id: Payment session UUID (schema 1.1 only)
        schema_version: Callback schema version — None for legacy, "1.1" for signed
        merchant: Merchant information (name, PIB, address)
        refunded_amount: Amount refunded (refund callbacks only)
        refunded_items: Items included in the refund (refund callbacks only)
        refundable: Remaining refundable amount after this refund (refund callbacks only)
    """

    order_id: Optional[str]
    total: Decimal
    currency: str
    success: bool
    tx_id: str
    tx_meta: Dict[str, Any]
    datetime: datetime
    callback_type: Optional[str] = None
    session_id: Optional[str] = None
    schema_version: Optional[str] = None
    merchant: Optional[MerchantInfo] = None
    refunded_amount: Optional[Decimal] = None
    refunded_items: Optional[List[RefundedItem]] = None
    refundable: Optional[Decimal] = None


@dataclass
class PaymentCallbackRaw(Serializable):
    """
    Raw payment callback data from the gateway (legacy generic format).

    This is used internally to deserialize the callback payload.
    """

    order_id: Optional[str]
    total: str
    currency: str
    success: int
    tx_id: str
    tx_meta: Dict[str, Any]
    datetime: str
    signature: str
    merchant: Optional[Dict[str, Any]] = None

    def to_callback(self) -> PaymentCallback:
        """
        Convert raw callback data to parsed PaymentCallback.

        Returns:
            PaymentCallback with properly typed fields
        """
        return PaymentCallback(
            order_id=self.order_id,
            total=Decimal(self.total),
            currency=self.currency,
            success=True if self.success == 1 else False,
            tx_id=self.tx_id,
            tx_meta=self.tx_meta,
            datetime=datetime.strptime(self.datetime, "%Y-%m-%d %H:%M"),
            merchant=MerchantInfo.from_dict(self.merchant) if self.merchant else None,
        )


@dataclass
class SignedPaymentCallbackRaw(Serializable):
    """
    Raw payment callback data from the gateway (generic_signed schema 1.1).
    """

    type: str
    status: str
    schema: str
    order_id: Optional[str]
    session_id: str
    event_id: str
    tx_meta: Dict[str, Any]
    timestamp: str
    currency: str
    total: Optional[str] = None
    merchant: Optional[Dict[str, Any]] = None
    refunded_amount: Optional[str] = None
    refunded_items: Optional[List[Dict[str, Any]]] = None
    refundable: Optional[float] = None
    signature: str = ""

    def to_callback(self) -> PaymentCallback:
        """
        Convert schema 1.1 callback data to parsed PaymentCallback.

        Returns:
            PaymentCallback with properly typed fields
        """
        amount = self.total if self.total is not None else self.refunded_amount
        parsed_items = (
            [RefundedItem(code=item.get("code"), qty=item["qty"]) for item in self.refunded_items]
            if self.refunded_items
            else None
        )
        return PaymentCallback(
            order_id=self.order_id,
            total=Decimal(str(amount)) if amount else Decimal("0"),
            currency=self.currency,
            success=self.status == "success",
            tx_id=self.event_id,
            tx_meta=self.tx_meta,
            datetime=parse_moment(self.timestamp),
            callback_type=self.type,
            session_id=self.session_id,
            schema_version=self.schema,
            merchant=MerchantInfo.from_dict(self.merchant) if self.merchant else None,
            refunded_amount=Decimal(self.refunded_amount) if self.refunded_amount else None,
            refunded_items=parsed_items,
            refundable=Decimal(str(self.refundable)) if self.refundable is not None else None,
        )


@dataclass
class PaymentOption(Serializable):
    """
    A payment provider option available for a session.

    Attributes:
        id: Payment provider identifier
        name: Payment provider display name
    """

    id: str
    name: str


@dataclass
class PaymentConfig(Serializable):
    """
    Platform payment configuration for a session.

    Attributes:
        fields_display: Fields to display (e.g., 'address_shipping', 'customer_gid')
        fields_require: Fields to require (e.g., 'phone', 'email_confirm')
        shipping_countries: Allowed shipping country codes
        skip_details_form: Whether to skip the customer details form
        allow_company: Whether to allow company-type customers
        skip_recaptcha: Whether to skip reCAPTCHA verification
    """

    fields_display: Optional[List[str]]
    fields_require: Optional[List[str]]
    shipping_countries: Optional[List[str]]
    skip_details_form: Optional[bool]
    allow_company: Optional[bool]
    skip_recaptcha: Optional[bool]


@dataclass
class SessionCustomerInfo(Serializable):
    """
    Customer information associated with a payment session.

    Attributes:
        first_name: Customer's first name
        last_name: Customer's last name
        email: Customer's email address
        phone: Customer's phone number
        address: Customer's address details
        type: Customer type ('company' or 'person')
        cgid: Customer government ID
    """

    first_name: Optional[str]
    last_name: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    address: Optional[CustomerAddress]
    type: Optional[str]
    cgid: Optional[str]


@dataclass
class CartItem(Serializable):
    """
    An item in a payment session shopping cart.

    Attributes:
        id: Server-assigned item identifier
        name: Item name
        description: Item description
        price: Item price
        tax: Tax amount
        tax_schema: Tax schema type (e.g., 'VAT', 'No_VAT', 'Reduced_VAT')
        quantity: Item quantity
        client_item_id: Client-provided item identifier
        refunded_quantity: Number of refunded units
    """

    id: str
    name: str
    description: Optional[str]
    price: float
    tax: float
    tax_schema: str
    quantity: int
    client_item_id: Optional[str]
    refunded_quantity: int


@dataclass
class ShoppingCart(Serializable):
    """
    Shopping cart with items and total price.

    Attributes:
        items: List of cart items
        currency: Currency code
        total_price: Total price of the cart
    """

    items: List[CartItem]
    currency: str
    total_price: float


@dataclass
class PaymentSessionDetails(Serializable):
    """
    Detailed information about a payment session.

    Returned by GET /v1/session/{session_id}.

    Attributes:
        session_id: Payment session identifier
        language_code: Current language code
        supported_languages: List of supported language codes
        payment_config: Platform payment configuration
        customer: Customer information
        shopping_cart: Shopping cart with items and total
        payment_options: Available payment providers
        terms_url: URL to the terms of service
    """

    session_id: str
    language_code: str
    supported_languages: List[str]
    payment_config: Optional[PaymentConfig]
    customer: SessionCustomerInfo
    shopping_cart: ShoppingCart
    payment_options: List[PaymentOption]
    terms_url: str


@dataclass
class CreateOrderRequest(Serializable):
    """
    Internal request model for creating an order.

    This wraps all the data needed to create a payment session.
    """

    platform_id: UUID
    currency: TCurrency
    language: TLanguage
    order_id: str
    customer: Dict[str, Any]
    items: List[Dict[str, Any]]
    total: Decimal
    response: str
    signature: str


@dataclass
class InitCustomerInfo(Serializable):
    """
    Customer information required to initiate a payment session.

    Attributes:
        first_name: Customer's first name (required)
        last_name: Customer's last name (required)
        email: Customer's email address (required)
        phone: Customer's phone number
        address: Customer's billing address
        type: Customer type ('company' or 'person')
        cgid: Customer government ID (required for non-RS shipping)
    """

    first_name: str
    last_name: str
    email: str
    phone: Optional[str]
    address: Optional[CustomerAddress]
    type: Optional[str]
    cgid: Optional[str]

    def validate(self) -> None:
        """
        Validate customer info fields.

        Raises:
            InvalidArgumentError: If any required field is missing
        """
        if not self.first_name:
            raise InvalidArgumentError("'first_name' is required")
        if not self.last_name:
            raise InvalidArgumentError("'last_name' is required")
        if not self.email:
            raise InvalidArgumentError("'email' is required")
        if self.type is not None and self.type not in ("company", "person"):
            raise InvalidArgumentError(f"invalid 'type' value '{self.type}', must be 'company' or 'person'")


@dataclass
class PaymentUrlRequest(Serializable):
    """
    Internal request model for getting a payment URL.

    This wraps the data needed to initiate a payment session.
    """

    payment_option_id: UUID
    customer: Dict[str, Any]
    address_shipping: Optional[Dict[str, Any]]
    language_code: TLanguage
    terms_accepted: bool


@dataclass
class PaymentUrlResult(Serializable):
    """
    Result of a payment URL request.

    Attributes:
        sessionId: Payment session identifier
        type: Payment gateway type ('redirect' or 'form-data')
        paymentUrl: URL to redirect the customer for payment
        metadata: Additional metadata from the payment gateway
    """

    sessionId: str
    type: Optional[str]
    paymentUrl: Optional[str]
    metadata: Optional[Dict[str, Any]]


@dataclass
class RefundItem(Serializable):
    """
    An item to include in a refund request.

    Attributes:
        item_id: Server-assigned item UUID
        refund_quantity: Number of units to refund (must be > 0)
        item_code: Optional client-provided item code/SKU
    """

    item_id: str
    refund_quantity: int
    item_code: Optional[str] = None


@dataclass
class RefundRequest(Serializable):
    """Internal request model for a signed refund."""

    platform_id: UUID
    session_id: UUID
    is_full_refund: bool
    reason: str
    signature: str
    refund_items: Optional[List[RefundItem]] = None


@dataclass
class RefundResponse(Serializable):
    """
    Response from a refund operation.

    Attributes:
        session_id: Payment session identifier
        session_status: New session status (REFUNDED or PARTIALLY_REFUNDED)
        original_transaction_id: ID of the original payment transaction
        refund_transaction_id: ID of the new refund transaction
        refund_amount: Amount refunded
        original_amount: Original transaction amount
        currency: Currency code
        refund_time: Timestamp of the refund
        fiscal_invoice_id: Fiscal invoice ID (if applicable)
        fiscal_receipt_url: URL to fiscal receipt (if applicable)
        refund_status: 'completed' when the money went back; 'pending' when the provider took the refund but has not
            confirmed it yet: do not refund again, check the order status later. None from an older gateway
    """

    session_id: str
    session_status: str
    original_transaction_id: str
    refund_transaction_id: str
    refund_amount: float
    original_amount: float
    currency: str
    refund_time: str
    fiscal_invoice_id: Optional[str] = None
    fiscal_receipt_url: Optional[str] = None
    refund_status: Optional[str] = None


@dataclass
class CheckStatusRequest(Serializable):
    """Internal request model for a signed status check."""

    platform_id: UUID
    session_id: UUID
    signature: str


@dataclass
class OrderStatusItem(Serializable):
    """
    An item in the order status response.

    Attributes:
        id: Server-assigned item UUID
        name: Item name/description
        price: Unit price
        quantity: Original quantity ordered
        refunded_quantity: Number of units already refunded
        client_item_id: Optional client-provided item code/SKU
        tax_schema: Tax rate of the item (e.g., 'VAT', 'No_VAT', 'Reduced_VAT'); None from an older gateway
        tax: Percentage of that rate; None from an older gateway
    """

    id: str
    name: str
    price: float
    quantity: int
    refunded_quantity: int
    client_item_id: Optional[str] = None
    tax_schema: Optional[str] = None
    tax: Optional[float] = None


@dataclass
class OrderStatusResponse(Serializable):
    """
    Response from an order status check.

    Attributes:
        session_id: Payment session identifier
        client_order_id: Merchant's own order reference (if provided at creation)
        status: Session status (created, in_process, completed, failed, cancelled,
                refunded, partially_refunded, expired)
        created_at: Session creation timestamp (ISO 8601)
        total: Total order amount
        currency: Currency code (e.g. "RSD")
        refundable: Amount still available for refund (None if not applicable)
        customer_name: Customer full name (if provided)
        customer_email: Customer email (if provided)
        error_code: Error code from payment provider (if payment failed)
        error_message: Human-readable error message (if payment failed)
        fiscal_receipt_url: URL to fiscal receipt (if applicable)
        items: Order items with refund tracking
        fiscal_type: Receipt type sent when the session was opened (None if none was sent, or from an older gateway)
    """

    session_id: str
    status: str
    created_at: str
    total: float
    currency: str
    items: List[OrderStatusItem]
    client_order_id: Optional[str] = None
    refundable: Optional[float] = None
    customer_name: Optional[str] = None
    customer_email: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    fiscal_receipt_url: Optional[str] = None
    fiscal_type: Optional[str] = None
