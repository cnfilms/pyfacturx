"""
Real-life invoices: French invoices and credit notes sent to an approved platform (basicwl or
en16931_fe) and German ZUGFeRD invoices (en16931_fe). Their XML is frozen in
tests/snapshots/xml.
"""

from datetime import date
from decimal import Decimal
from typing import Callable, Dict, List, Optional, Tuple

from pyfacturx.levels import Level
from pyfacturx.models import (
    BillingPeriod,
    CrossIndustryInvoice,
    DocumentTypeCode,
    ElectronicAddress,
    Identifier,
    InvoiceReference,
    LineItem,
    MonetarySummation,
    Note,
    PaymentMeans,
    PaymentMeansCode,
    PaymentTerms,
    PostalAddress,
    ProductCharacteristic,
    ShipToParty,
    TradeParty,
    TradeTax,
)

CENT = Decimal("0.01")
SIRET = "0009"
SIREN = "0002"
FR_PLATFORM = "0225"


def _totals(
    taxes: List[TradeTax], allowance_total: Optional[Decimal] = None
) -> MonetarySummation:
    basis = sum((tax.basis_amount for tax in taxes), Decimal("0"))
    tax_total = sum((tax.calculated_amount for tax in taxes), Decimal("0"))
    return MonetarySummation(
        line_total=basis,
        tax_basis_total=basis,
        tax_total=tax_total,
        grand_total=basis + tax_total,
        due_payable=basis + tax_total,
        allowance_total=allowance_total,
    )


# ------------------------------------------------------------------------------------------------
# French invoices
# ------------------------------------------------------------------------------------------------
FR_SELLER_SIRET = "12345678900011"
FR_BUYER_SIRET = "98765432100022"

# (montant_reel, coef_mult, num_bordereau, taux_reel, description)
FR_LINES: List[Tuple[Decimal, Decimal, str, float, Optional[str]]] = [
    (Decimal("50.00"), Decimal("1.1"), "", 50.0, "MG"),
    (Decimal("8.81"), Decimal("1.1"), "06993", 50.0, None),
    (Decimal("25.00"), Decimal("1.2"), "06994", 0.0, "Frais de port"),
]

FR_NOTES = [
    Note(
        "Tout retard de paiement donnera lieu a une penalite egale a 3 fois le taux legal",
        "PMD",
    ),
    Note("Indemnite forfaitaire de 40 euros pour frais de recouvrement", "PMT"),
    Note("Montant net d'escompte. TVA acquittee sur les debits.", "AAB"),
]


def _fr_document(level: Level, type_code: DocumentTypeCode) -> CrossIndustryInvoice:
    legal_id = FR_SELLER_SIRET[:9] if level == Level.EN16931_FE else FR_SELLER_SIRET
    buyer_legal_id = FR_BUYER_SIRET[:9] if level == Level.EN16931_FE else FR_BUYER_SIRET
    seller = TradeParty(
        name="FOURNISSEUR TEST",
        global_id=Identifier(FR_SELLER_SIRET, SIRET),
        legal_registration=Identifier(legal_id, SIREN),
        address=PostalAddress(
            country_code="FR",
            post_code="75003",
            line_one="1 RUE DES ARCHIVES",
            city="PARIS",
        ),
        electronic_address=ElectronicAddress(FR_PLATFORM, "123456789"),
        vat_id="FR12123456789",
    )
    buyer = TradeParty(
        name="CINEMA TEST SARL",
        global_id=Identifier(FR_BUYER_SIRET, SIRET),
        legal_registration=Identifier(buyer_legal_id, SIREN),
        address=PostalAddress(
            country_code="FR",
            post_code="69001",
            line_one="2 PLACE DU CINEMA",
            city="LYON",
        ),
        electronic_address=ElectronicAddress(FR_PLATFORM, "987654321"),
        vat_id="FR98987654321",
    )

    breakdown: Dict[Decimal, Tuple[Decimal, Decimal]] = {}
    for amount, coef, _, _, _ in FR_LINES:
        basis, tax = breakdown.get(coef, (Decimal("0"), Decimal("0")))
        breakdown[coef] = (
            basis + amount,
            tax + (amount * coef - amount).quantize(CENT),
        )
    taxes = [
        TradeTax(
            basis_amount=basis,
            calculated_amount=tax,
            category_code="S",
            rate=Decimal(str(float((coef - 1) * 100))),
        )
        for coef, (basis, tax) in breakdown.items()
    ]
    lines = [
        LineItem(
            line_id=str(index),
            name="FILM TEST",
            net_price=amount,
            line_total=amount,
            vat_category_code="S",
            vat_rate=((coef - 1) * 100).quantize(CENT),
            seller_assigned_id="160000",
            buyer_assigned_id=num_bordereau,
            description=description,
            characteristics=[ProductCharacteristic("TAUX_LOCATION", str(taux))],
        )
        for index, (amount, coef, num_bordereau, taux, description) in enumerate(
            FR_LINES, start=1
        )
    ]

    invoice_date = date(2026, 9, 30)
    if type_code == DocumentTypeCode.INVOICE:
        number, issue_date, due_date = "260900001", invoice_date, date(2026, 10, 30)
        notes = FR_NOTES + [
            Note(
                "FOURNISSEUR TEST SAS - RCS PARIS - APE : 5913A - SIRET : "
                + FR_SELLER_SIRET,
                "ABL",
            )
        ]
        preceding = None
    else:
        number, issue_date, due_date = (
            "A260900001",
            date(2026, 10, 15),
            date(2026, 10, 15),
        )
        notes = list(FR_NOTES)
        preceding = InvoiceReference("260900001", invoice_date)

    return CrossIndustryInvoice(
        number=number,
        type_code=type_code,
        issue_date=issue_date,
        currency="EUR",
        seller=seller,
        buyer=buyer,
        taxes=taxes,
        totals=_totals(
            taxes, allowance_total=Decimal("0") if level == Level.EN16931_FE else None
        ),
        notes=notes,
        lines=lines,
        buyer_reference="04373 DGATL-DC-PAICT",
        buyer_order_reference="547/070",
        contract_reference="547/070",
        ship_to=ShipToParty(
            "123456", "LE CINEMA", PostalAddress(country_code="FR", city="LYON")
        ),
        delivery_date=invoice_date,
        payment_means=PaymentMeans(
            PaymentMeansCode.SEPA_CREDIT_TRANSFER,
            iban="FR7600000000000000000000000",
            account_name="BANQUE TEST",
            bic="TESTFRPP",
        ),
        billing_period=BillingPeriod(invoice_date, invoice_date),
        payment_terms=PaymentTerms(due_date=due_date),
        preceding_invoice=preceding,
        business_process="S1" if level == Level.EN16931_FE else None,
    )


# ------------------------------------------------------------------------------------------------
# German ZUGFeRD invoices
# ------------------------------------------------------------------------------------------------
# (amount_ht, vat_rate, label, identifier)
DE_LINES: List[Tuple[Decimal, Decimal, str, Optional[str]]] = [
    (Decimal("1000.00"), Decimal("19.00"), "Festpreis Film A", "4711-01"),
    (Decimal("0.05"), Decimal("19.00"), "Werbung", None),
    (Decimal("100.00"), Decimal("7.00"), "Festpreis Film B", "4711-02"),
]


def _de_document(
    type_code: DocumentTypeCode, iban: bool = True, preceding: Optional[str] = None
) -> CrossIndustryInvoice:
    breakdown: Dict[Decimal, Decimal] = {}
    for amount, rate, _, _ in DE_LINES:
        breakdown[rate] = breakdown.get(rate, Decimal("0")) + amount
    taxes = [
        TradeTax(
            basis_amount=basis,
            calculated_amount=(basis * rate / 100).quantize(CENT),
            category_code="S",
            rate=rate,
        )
        for rate, basis in breakdown.items()
    ]
    return CrossIndustryInvoice(
        number="2026-0001",
        type_code=type_code,
        issue_date=date(2026, 11, 25),
        currency="EUR",
        seller=TradeParty(
            name="Verleih GmbH",
            address=PostalAddress(
                country_code="DE",
                post_code="10115",
                line_one="Hauptstr. 1",
                city="Berlin",
            ),
            vat_id="DE123456789",
        ),
        buyer=TradeParty(
            name="Kino GmbH",
            address=PostalAddress(
                country_code="DE",
                post_code="80331",
                line_one="Kinoweg 2",
                city="Muenchen",
            ),
            vat_id="DE987654321",
        ),
        taxes=taxes,
        totals=_totals(taxes, allowance_total=Decimal("0")),
        lines=[
            LineItem(
                line_id=str(index),
                name=label,
                net_price=amount,
                line_total=amount,
                vat_category_code="S",
                vat_rate=rate,
                seller_assigned_id=identifier,
            )
            for index, (amount, rate, label, identifier) in enumerate(DE_LINES, start=1)
        ],
        delivery_date=date(2026, 11, 25),
        payment_means=(
            PaymentMeans(
                PaymentMeansCode.SEPA_CREDIT_TRANSFER,
                iban="DE89370400440532013000",
                bic="COBADEFFXXX",
            )
            if iban
            else None
        ),
        billing_period=BillingPeriod(date(2026, 11, 19), date(2026, 11, 25)),
        payment_terms=PaymentTerms(
            description="#SKONTO#TAGE=14#PROZENT=3.00#\n", due_date=date(2026, 12, 9)
        ),
        preceding_invoice=InvoiceReference(preceding, date(2026, 11, 20))
        if preceding
        else None,
    )


SCENARIOS: Dict[str, Tuple[Level, Callable[[], CrossIndustryInvoice]]] = {
    "fr_invoice_basicwl": (
        Level.BASICWL,
        lambda: _fr_document(Level.BASICWL, DocumentTypeCode.INVOICE),
    ),
    "fr_credit_note_basicwl": (
        Level.BASICWL,
        lambda: _fr_document(Level.BASICWL, DocumentTypeCode.CREDIT_NOTE),
    ),
    "fr_invoice_en16931_fe": (
        Level.EN16931_FE,
        lambda: _fr_document(Level.EN16931_FE, DocumentTypeCode.INVOICE),
    ),
    "fr_credit_note_en16931_fe": (
        Level.EN16931_FE,
        lambda: _fr_document(Level.EN16931_FE, DocumentTypeCode.CREDIT_NOTE),
    ),
    "de_invoice": (Level.EN16931_FE, lambda: _de_document(DocumentTypeCode.INVOICE)),
    "de_credit_note_without_iban": (
        Level.EN16931_FE,
        lambda: _de_document(
            DocumentTypeCode.CREDIT_NOTE, iban=False, preceding="2026-0042"
        ),
    ),
    "de_corrected_invoice": (
        Level.EN16931_FE,
        lambda: _de_document(DocumentTypeCode.CORRECTED_INVOICE, preceding="2026-0042"),
    ),
}
