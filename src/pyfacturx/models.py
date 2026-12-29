"""
Cross Industry Invoice (CII) model: plain data, no XML.

Names follow the business meaning; the EN 16931 business terms (BT-xx / BG-xx) are given in
the comments so a field can be traced to the norm. ``None`` (or an empty string) means "not
written": a missing required value is reported by the XSD validation, it never raises here.

Repeated blocks (0..n / 1..n) are lists: each item is written as its own XML block, nothing is
inherited from the previous one.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Optional


class DocumentTypeCode(str, Enum):
    """BT-3 (UNTDID 1001)"""

    INVOICE = "380"
    CREDIT_NOTE = "381"
    CORRECTED_INVOICE = "384"


class PaymentMeansCode(str, Enum):
    """BT-81 (UNTDID 4461)"""

    CASH = "10"
    CHEQUE = "20"
    CREDIT_TRANSFER = "30"
    SEPA_CREDIT_TRANSFER = "58"


@dataclass(frozen=True)
class Identifier:
    """An identifier and its scheme, e.g. ``Identifier("12345678900011", "0009")`` for a SIRET."""

    value: str
    scheme_id: str


@dataclass(frozen=True)
class ElectronicAddress:
    """BT-34 / BT-49, e.g. ``ElectronicAddress("0225", "123456789")`` on a French platform."""

    scheme_id: str
    value: str


@dataclass
class PostalAddress:
    """BG-5 / BG-8 / BG-15"""

    country_code: str  # BT-40 / BT-55 (ISO 3166-1 alpha-2)
    post_code: Optional[str] = None
    line_one: Optional[str] = None
    line_two: Optional[str] = None
    line_three: Optional[str] = None
    city: Optional[str] = None


@dataclass
class TradeParty:
    """Seller (BG-4) or buyer (BG-7)."""

    name: str  # BT-27 / BT-44
    global_id: Optional[Identifier] = None  # BT-29 / BT-46, e.g. SIRET (0009)
    legal_registration: Optional[Identifier] = None  # BT-30 / BT-47, e.g. SIREN (0002)
    address: Optional[PostalAddress] = None
    electronic_address: Optional[ElectronicAddress] = None  # BT-34 / BT-49
    vat_id: Optional[str] = None  # BT-31 / BT-48


@dataclass
class ShipToParty:
    """Deliver to (BG-13): only written by levels that carry it (EN 16931)."""

    identifier: Optional[str] = None  # BT-71
    name: Optional[str] = None  # BT-70
    address: Optional[PostalAddress] = None  # BG-15


@dataclass
class Note:
    """BG-1"""

    content: str  # BT-22
    subject_code: Optional[str] = None  # BT-21 (UNTDID 4451), e.g. PMD, PMT, AAB, ABL


@dataclass
class PaymentMeans:
    """BG-16"""

    type_code: PaymentMeansCode  # BT-81
    iban: Optional[str] = None  # BT-84
    account_name: Optional[str] = None  # BT-85 (EN 16931 only)
    bic: Optional[str] = None  # BT-86 (EN 16931 only)


@dataclass
class PaymentTerms:
    description: Optional[str] = None  # BT-20 (EN 16931 only), e.g. German Skonto
    due_date: Optional[date] = None  # BT-9


@dataclass
class BillingPeriod:
    """BG-14 (EN 16931 only)"""

    start: Optional[date] = None  # BT-73
    end: Optional[date] = None  # BT-74


@dataclass
class TradeTax:
    """VAT breakdown (BG-23), one per VAT category and rate."""

    basis_amount: Decimal  # BT-116
    calculated_amount: Decimal  # BT-117
    category_code: str  # BT-118 (UNTDID 5305), e.g. S, O
    rate: Decimal  # BT-119


@dataclass
class MonetarySummation:
    """BG-22"""

    line_total: Decimal  # BT-106
    tax_basis_total: Decimal  # BT-109
    tax_total: Decimal  # BT-110
    grand_total: Decimal  # BT-112
    due_payable: Decimal  # BT-115
    allowance_total: Optional[Decimal] = None  # BT-107


@dataclass
class InvoiceReference:
    """Preceding invoice (BG-3), for credit notes and corrected invoices."""

    number: str  # BT-25
    issue_date: Optional[date] = None  # BT-26


@dataclass
class ProductCharacteristic:
    """BG-32"""

    description: str  # BT-160
    value: str  # BT-161


@dataclass
class LineItem:
    """Invoice line (BG-25): only written by levels that carry lines (EN 16931)."""

    line_id: str  # BT-126
    name: str  # BT-153
    net_price: Decimal  # BT-146
    line_total: Decimal  # BT-131
    vat_category_code: str  # BT-151
    vat_rate: Decimal  # BT-152
    billed_quantity: Decimal = Decimal("1")  # BT-129
    unit_code: str = "C62"  # BT-130 (C62 = one)
    seller_assigned_id: Optional[str] = None  # BT-155
    buyer_assigned_id: Optional[str] = None  # BT-156
    description: Optional[str] = None  # BT-154
    characteristics: list[ProductCharacteristic] = field(default_factory=list)


@dataclass
class CrossIndustryInvoice:
    number: str  # BT-1
    type_code: DocumentTypeCode  # BT-3
    issue_date: date  # BT-2
    currency: str  # BT-5 (ISO 4217)
    seller: TradeParty
    buyer: TradeParty
    taxes: list[TradeTax]  # 1..n
    totals: MonetarySummation
    notes: list[Note] = field(default_factory=list)
    lines: list[LineItem] = field(default_factory=list)
    buyer_reference: Optional[str] = None  # BT-10, e.g. Chorus Pro service code
    buyer_order_reference: Optional[str] = None  # BT-13
    contract_reference: Optional[str] = None  # BT-12
    ship_to: Optional[ShipToParty] = None
    delivery_date: Optional[date] = None  # BT-72
    payment_means: Optional[PaymentMeans] = None
    billing_period: Optional[BillingPeriod] = None
    payment_terms: Optional[PaymentTerms] = None
    preceding_invoice: Optional[InvoiceReference] = None
    business_process: Optional[str] = (
        None  # BT-23, e.g. S1 on a French platform (services invoice)
    )
