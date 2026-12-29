"""
EN 16931 business rules (official schematron, see tests/en16931) on the XML that
pyfacturx writes for the ``en16931_fe`` level.

The scenarios mirror how the library is used in production:
- French invoices / credit notes sent to an approved platform (seller and buyer SIRET / SIREN,
  legal notes PMD / PMT / AAB / ABL, several VAT rates, zero amount line...)
- German ZUGFeRD invoices (no SIRET, USt-IdNr only, SEPA transfer, Skonto in BT-20, credit
  note and corrected invoice 384 referencing the preceding invoice)

Negative witnesses make sure the validator really rejects an invoice that breaks a rule while
staying XSD valid.

Requires the ``dev`` dependency group (saxonche): ``uv run --group dev pytest``.
"""

import unittest
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Optional

from lxml import etree

from pyfacturx.builder import CrossIndustryInvoiceBuilder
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
from pyfacturx.namespaces import NSMAP
from pyfacturx.xml_service import serialize
from tests.en16931 import VERSION, en16931_fatal_rules, en16931_report, saxon_available

CENT = Decimal("0.01")
FR_SELLER_SIRET = "12345678900011"
FR_BUYER_SIRET = "98765432100022"


def _xml(invoice: CrossIndustryInvoice) -> bytes:
    return serialize(CrossIndustryInvoiceBuilder(Level.EN16931_FE).build(invoice))


def _totals(taxes: list[TradeTax]) -> MonetarySummation:
    basis = sum((tax.basis_amount for tax in taxes), Decimal("0"))
    tax_total = sum((tax.calculated_amount for tax in taxes), Decimal("0"))
    return MonetarySummation(
        basis, basis, tax_total, basis + tax_total, basis + tax_total
    )


# ------------------------------------------------------------------------------------------------
# French invoices (approved platform, EN16931 FE)
# ------------------------------------------------------------------------------------------------
FR_NOTES = [
    Note(
        "Tout retard de paiement donnera lieu a une penalite egale a 3 fois le taux legal.",
        "PMD",
    ),
    Note(
        "Indemnite forfaitaire de 40 euros pour frais de recouvrement (C.Com. art. D.441-5).",
        "PMT",
    ),
    Note("Montant net d'escompte. TVA acquittee sur les debits.", "AAB"),
]
FR_NOTE_ABL = Note(
    "Fournisseur Test SAS - RCS Paris 123 456 789 - APE : 5913A - SIRET : 12345678900011",
    "ABL",
)


def _fr_line(
    amount: Decimal,
    rate: Decimal,
    num_bordereau: str,
    description: Optional[str] = None,
) -> LineItem:
    return LineItem(
        line_id="",  # numbered by _fr_document
        name="Film Test",
        net_price=amount,
        line_total=amount,
        vat_category_code="S",
        vat_rate=rate,
        seller_assigned_id="160000",
        buyer_assigned_id=num_bordereau,
        description=description,
        characteristics=[ProductCharacteristic("TAUX_LOCATION", "50.0")],
    )


def _fr_tax(basis: Decimal, rate: int) -> TradeTax:
    """header rate written as str(float), e.g. '10.0'"""
    return TradeTax(
        basis, (basis * rate / 100).quantize(CENT), "S", Decimal(str(float(rate)))
    )


def _fr_document(
    type_code: DocumentTypeCode,
    taxes: list[TradeTax],
    lines: list[LineItem],
    **extra: object,
) -> CrossIndustryInvoice:
    invoice_date = date(2026, 9, 30)
    invoice = CrossIndustryInvoice(
        number="260900001",
        type_code=type_code,
        issue_date=invoice_date,
        currency="EUR",
        seller=TradeParty(
            name="Fournisseur Test",
            global_id=Identifier(FR_SELLER_SIRET, "0009"),
            legal_registration=Identifier(
                FR_SELLER_SIRET[:9], "0002"
            ),  # EN16931 FE: SIREN
            address=PostalAddress(
                country_code="FR",
                post_code="75003",
                line_one="1 rue des Archives",
                city="Paris",
            ),
            electronic_address=ElectronicAddress("0225", "123456789"),
            vat_id="FR12123456789",
        ),
        buyer=TradeParty(
            name="Cinema Test SARL",
            global_id=Identifier(FR_BUYER_SIRET, "0009"),
            legal_registration=Identifier(FR_BUYER_SIRET[:9], "0002"),
            address=PostalAddress(
                country_code="FR",
                post_code="69001",
                line_one="2 place du Cinema",
                city="Lyon",
            ),
            electronic_address=ElectronicAddress("0225", "987654321"),
            vat_id="FR98987654321",
        ),
        taxes=taxes,
        totals=_totals(taxes),
        notes=FR_NOTES
        + ([FR_NOTE_ABL] if type_code == DocumentTypeCode.INVOICE else []),
        lines=[
            replace(line, line_id=str(index))
            for index, line in enumerate(lines, start=1)
        ],
        ship_to=ShipToParty(
            "123456", "Le Cinema", PostalAddress(country_code="FR", city="Lyon")
        ),
        delivery_date=invoice_date,
        payment_means=PaymentMeans(
            PaymentMeansCode.SEPA_CREDIT_TRANSFER,
            iban="FR7600000000000000000000000",
            account_name="Banque Test",
            bic="TESTFRPP",
        ),
        billing_period=BillingPeriod(invoice_date, invoice_date),
        payment_terms=PaymentTerms(due_date=date(2026, 10, 30)),
        business_process="S1",
    )
    return replace(invoice, **extra)


# ------------------------------------------------------------------------------------------------
# German ZUGFeRD invoices
# ------------------------------------------------------------------------------------------------
def _de_line(
    amount: Decimal,
    rate: Decimal,
    label: str = "Festpreis Film",
    identifier: str = "4711-01",
) -> LineItem:
    return LineItem(
        line_id="",
        name=label,
        net_price=amount,
        line_total=amount,
        vat_category_code="S",
        vat_rate=rate,
        seller_assigned_id=identifier,
    )


def _de_tax(basis: Decimal, rate: Decimal) -> TradeTax:
    return TradeTax(basis, (basis * rate / 100).quantize(CENT), "S", rate)


def _de_document(
    type_code: DocumentTypeCode,
    taxes: list[TradeTax],
    lines: list[LineItem],
    iban: bool = True,
    seller_vat_id: Optional[str] = "DE123456789",
    **extra: object,
) -> CrossIndustryInvoice:
    invoice = CrossIndustryInvoice(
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
            vat_id=seller_vat_id,
        ),
        buyer=TradeParty(
            name="Kino GmbH",
            address=PostalAddress(
                country_code="DE",
                post_code="80331",
                line_one="Kinoweg 2",
                city="Muenchen",
            ),
        ),
        taxes=taxes,
        totals=_totals(taxes),
        lines=[
            replace(line, line_id=str(index))
            for index, line in enumerate(lines, start=1)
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
        payment_terms=PaymentTerms(due_date=date(2026, 12, 9)),
    )
    return replace(invoice, **extra)


@unittest.skipUnless(saxon_available(), "saxonche not installed (uv sync --group dev)")
class En16931SchematronTestCase(unittest.TestCase):
    maxDiff = None

    def assert_en16931_valid(self, invoice: CrossIndustryInvoice) -> None:
        report = en16931_report(_xml(invoice))
        fatal = [
            "%s : %s" % (rule, message)
            for flag, rule, message in report
            if flag == "fatal"
        ]
        self.assertEqual([], fatal, "EN 16931 schematron %s: failed rules" % VERSION)

    def assert_rejected(self, xml: bytes, rule: str) -> None:
        self.assertIn(rule, en16931_fatal_rules(xml))


class TestFrenchInvoices(En16931SchematronTestCase):
    def test_simple_invoice(self):
        invoice = _fr_document(
            DocumentTypeCode.INVOICE,
            [_fr_tax(Decimal("10.73"), 10)],
            [_fr_line(Decimal("10.73"), Decimal("10.00"), "00335")],
        )
        self.assert_en16931_valid(invoice)

    def test_several_lines_with_zero_amount(self):
        lines = [
            _fr_line(Decimal("0.00"), Decimal("10.00"), "05069"),
            _fr_line(Decimal("18.38"), Decimal("10.00"), "05068"),
            _fr_line(Decimal("152.40"), Decimal("10.00"), "05070"),
        ]
        self.assert_en16931_valid(
            _fr_document(
                DocumentTypeCode.INVOICE, [_fr_tax(Decimal("170.78"), 10)], lines
            )
        )

    def test_several_vat_rates(self):
        lines = [
            _fr_line(Decimal("185.20"), Decimal("10.00"), "00412"),
            _fr_line(Decimal("64.15"), Decimal("10.00"), "00413"),
            _fr_line(Decimal("25.00"), Decimal("20.00"), "00414", "Frais de port"),
        ]
        taxes = [_fr_tax(Decimal("249.35"), 10), _fr_tax(Decimal("25.00"), 20)]
        self.assert_en16931_valid(_fr_document(DocumentTypeCode.INVOICE, taxes, lines))

    def test_minimum_guarantee_and_line_at_same_rate(self):
        """one VAT breakdown on the sum of both lines (BR-S-08 / BR-CO-17)"""
        lines = [
            _fr_line(Decimal("50.00"), Decimal("10.00"), "", "MG"),
            _fr_line(Decimal("8.81"), Decimal("10.00"), "06993"),
        ]
        self.assert_en16931_valid(
            _fr_document(
                DocumentTypeCode.INVOICE, [_fr_tax(Decimal("58.81"), 10)], lines
            )
        )

    def test_chorus_buyer_reference_and_order(self):
        invoice = _fr_document(
            DocumentTypeCode.INVOICE,
            [_fr_tax(Decimal("10.73"), 10)],
            [_fr_line(Decimal("10.73"), Decimal("10.00"), "00335")],
            buyer_reference="04373 DGATL-DC-PAICT",
            buyer_order_reference="547/070",
            contract_reference="547/070",
        )
        self.assert_en16931_valid(invoice)

    def test_credit_note(self):
        lines = [
            _fr_line(Decimal("50.00"), Decimal("10.00"), "00412"),
            _fr_line(Decimal("25.00"), Decimal("20.00"), "00414", "Frais de port"),
        ]
        taxes = [_fr_tax(Decimal("50.00"), 10), _fr_tax(Decimal("25.00"), 20)]
        invoice = _fr_document(
            DocumentTypeCode.CREDIT_NOTE,
            taxes,
            lines,
            number="A260900001",
            preceding_invoice=InvoiceReference("260900001", date(2026, 9, 30)),
        )
        self.assert_en16931_valid(invoice)


class TestGermanInvoices(En16931SchematronTestCase):
    def test_invoice(self):
        invoice = _de_document(
            DocumentTypeCode.INVOICE,
            [_de_tax(Decimal("1000.00"), Decimal("19.00"))],
            [_de_line(Decimal("1000.00"), Decimal("19.00"))],
        )
        self.assert_en16931_valid(invoice)

    def test_vat_rounded_per_rate_not_per_line(self):
        lines = [_de_line(Decimal("0.05"), Decimal("19.00"), "a") for _ in range(3)]
        lines.append(_de_line(Decimal("100.00"), Decimal("7.00"), "b"))
        taxes = [
            _de_tax(Decimal("0.15"), Decimal("19.00")),
            _de_tax(Decimal("100.00"), Decimal("7.00")),
        ]
        self.assert_en16931_valid(_de_document(DocumentTypeCode.INVOICE, taxes, lines))

    def test_skonto_in_payment_terms(self):
        invoice = _de_document(
            DocumentTypeCode.INVOICE,
            [_de_tax(Decimal("100.00"), Decimal("19.00"))],
            [_de_line(Decimal("100.00"), Decimal("19.00"))],
            payment_terms=PaymentTerms(
                "#SKONTO#TAGE=14#PROZENT=3.00#\n", date(2026, 12, 9)
            ),
        )
        self.assert_en16931_valid(invoice)

    def test_credit_note_without_iban(self):
        invoice = _de_document(
            DocumentTypeCode.CREDIT_NOTE,
            [_de_tax(Decimal("20.00"), Decimal("7.00"))],
            [_de_line(Decimal("20.00"), Decimal("7.00"))],
            iban=False,
            preceding_invoice=InvoiceReference("2026-0042", date(2026, 11, 25)),
        )
        self.assert_en16931_valid(invoice)

    def test_corrected_invoice_with_skonto(self):
        invoice = _de_document(
            DocumentTypeCode.CORRECTED_INVOICE,
            [_de_tax(Decimal("20.00"), Decimal("7.00"))],
            [_de_line(Decimal("20.00"), Decimal("7.00"))],
            preceding_invoice=InvoiceReference("2026-0042", date(2026, 11, 25)),
            payment_terms=PaymentTerms(
                "#SKONTO#TAGE=14#PROZENT=2.50#\n", date(2026, 12, 9)
            ),
        )
        self.assert_en16931_valid(invoice)


class TestSchematronRejects(En16931SchematronTestCase):
    """The validator must reject an XSD valid invoice that breaks a business rule."""

    def _valid_fr_xml(self) -> etree._Element:
        invoice = _fr_document(
            DocumentTypeCode.INVOICE,
            [_fr_tax(Decimal("10.73"), 10)],
            [_fr_line(Decimal("10.73"), Decimal("10.00"), "00335")],
        )
        return etree.fromstring(_xml(invoice))

    def test_missing_seller_vat_id(self):
        xml = self._valid_fr_xml()
        for node in xml.xpath(
            "//ram:SellerTradeParty/ram:SpecifiedTaxRegistration", namespaces=NSMAP
        ):
            node.getparent().remove(node)
        self.assert_rejected(etree.tostring(xml), "BR-S-02")

    def test_inconsistent_grand_total(self):
        xml = self._valid_fr_xml()
        grand_total = xml.xpath("//ram:GrandTotalAmount", namespaces=NSMAP)[0]
        grand_total.text = str(Decimal(grand_total.text) + 1)
        self.assert_rejected(etree.tostring(xml), "BR-CO-15")

    def test_german_invoice_without_seller_vat_id(self):
        invoice = _de_document(
            DocumentTypeCode.INVOICE,
            [_de_tax(Decimal("10.00"), Decimal("19.00"))],
            [_de_line(Decimal("10.00"), Decimal("19.00"))],
            seller_vat_id=None,
        )
        self.assert_rejected(_xml(invoice), "BR-S-02")


if __name__ == "__main__":
    unittest.main()
