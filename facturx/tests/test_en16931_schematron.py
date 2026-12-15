"""
EN 16931 business rules (official schematron, see facturx/tests/en16931) on the XML that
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
from datetime import datetime
from decimal import Decimal
from io import BytesIO

from lxml import etree
from pypdf import PdfWriter

from facturx import FacturX
from facturx.tests.en16931 import VERSION, en16931_fatal_rules, en16931_report, saxon_available

LEVEL = "en16931_fe"
NS = {"ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"}
CENT = Decimal("0.01")

FR_SELLER_SIRET = "12345678900011"
FR_BUYER_SIRET = "98765432100022"


def _blank_pdf():
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    pdf = BytesIO()
    writer.write(pdf)
    pdf.seek(0)
    return pdf


def _date(year, month, day):
    return datetime(year, month, day)


def _build(fields, taxes, lines, notes=()):
    """
    :param fields: single valued fields, written in order
    :param taxes: VAT breakdown [(basis, tax, header rate, category)]
    :param lines: invoice lines, each a dict of line fields written in order
    :param notes: [(subject code, content)]
    """
    fx = FacturX(_blank_pdf(), flavor="factur-x", level=LEVEL)
    for name, value in fields.items():
        fx[name] = value
    # repeatable blocks: pyfacturx duplicates the XML block on each new assignment
    for subject_code, content in notes:
        fx["included_note_content"] = content
        fx["included_note_subject_code"] = subject_code
    for basis, tax, rate, category in taxes:
        fx["tva_type"] = "VAT"
        fx["tva_calculated"] = tax
        fx["tva_basis_amount"] = basis
        fx["tva_category_code"] = category
        fx["tva_rate_header"] = rate
    for index, line in enumerate(lines, start=1):
        fx["supply_chain_trade_line_item"] = ""
        fx["line_id"] = index
        for name, value in line.items():
            fx[name] = value
    return fx


def _totals(taxes):
    basis = sum((t[0] for t in taxes), Decimal(0))
    tax = sum((t[1] for t in taxes), Decimal(0))
    return {
        "amount_basis": basis,
        "amount_untaxed": basis,
        "amount_tax": tax,
        "amount_total": basis + tax,
        "amount_to_pay": basis + tax,
    }


# ------------------------------------------------------------------------------------------------
# French invoices (approved platform, EN16931 FE)
# ------------------------------------------------------------------------------------------------
FR_NOTES = [
    ("PMD", "Tout retard de paiement donnera lieu a une penalite egale a 3 fois le taux legal."),
    ("PMT", "Indemnite forfaitaire de 40 euros pour frais de recouvrement (C.Com. art. D.441-5)."),
    ("AAB", "Montant net d'escompte. TVA acquittee sur les debits."),
]
FR_NOTE_ABL = ("ABL", "Distri Test SAS - RCS Paris 123 456 789 - APE : 5913A - SIRET : 12345678900011")


def _fr_parties():
    return {
        "seller_name": "Distri Test",
        "seller_global_siret": FR_SELLER_SIRET,
        "seller_tva_intra": "FR12123456789",
        "seller_iban": "FR7600000000000000000000000",
        "seller_bic": "TESTFRPP",
        "seller_payment_type_code": 58,
        "seller_email": "0225:123456789",
        "seller_country": "FR",
        "seller_post_code": "75003",
        "seller_address": "1 rue des Archives",
        "seller_city_name": "Paris",
        "seller_account_name": "Banque Test",
        "seller_specified_siret": FR_SELLER_SIRET[:9],  # EN16931 FE: SIREN
        "buyer_siret": FR_BUYER_SIRET,
        "buyer_specified_siret": FR_BUYER_SIRET[:9],
        "buyer_name": "Cinema Test SARL",
        "buyer_address": "2 place du Cinema",
        "buyer_post_code": "69001",
        "buyer_city_name": "Lyon",
        "buyer_country": "FR",
        "buyer_tva_intra": "FR98987654321",
        "buyer_email": "0225:987654321",
        "shipping_country": "FR",
        "shipping_identifier": "123456",
        "shipping_address": "Le Cinema",
        "shipping_city": "Lyon",
    }


def _fr_line(amount, rate, num_bordereau, description=None):
    line = {
        "charge_amount": amount,
        "tva_rate_applicable_trade_tax": rate,
        "line_total_amount": amount,
        "buyer_assigned_item_identifier": num_bordereau,
        "item_name": "TAUX_LOCATION",
        "item_value": 50.0,
        "seller_assigned_item_identifier": "160000",
        "item_name_identifier": "Film Test",
    }
    if description:
        line["item_description"] = description
    return line


def _fr_tax(basis, rate):
    """rate as written by distri-api in the header: str(float), e.g. '10.0'"""
    tax = (basis * rate / 100).quantize(CENT)
    return basis, tax, str(float(rate)), "S"


def _fr_document(type_code, taxes, lines, **extra):
    date = _date(2026, 9, 30)
    fields = {
        **_fr_parties(),
        "date": date,
        "date_delivery": date,
        "type": type_code,
        "date_due": _date(2026, 10, 30),
        "billing_date_start": date,
        "billing_date_end": date,
        **_totals(taxes),
        **extra,
    }
    # invoice_number and avoir_number share the same path (BT-1): only one of them is written
    if "avoir_number" not in fields:
        fields["invoice_number"] = "260900001"
    notes = FR_NOTES + ([FR_NOTE_ABL] if type_code == 380 else [])
    return _build(fields, taxes, lines, notes)


# ------------------------------------------------------------------------------------------------
# German ZUGFeRD invoices
# ------------------------------------------------------------------------------------------------
def _de_document(type_code, taxes, lines, iban=True, seller_vat_id="DE123456789", **extra):
    fields = {
        "invoice_number": "2026-0001",
        "type": type_code,
        "currency": "EUR",
        "date": _date(2026, 11, 25),
        "date_due": _date(2026, 12, 9),
        "date_delivery": _date(2026, 11, 25),
        "billing_date_start": _date(2026, 11, 19),
        "billing_date_end": _date(2026, 11, 25),
        **extra,
        "seller_name": "Verleih GmbH",
        "seller_tva_intra": seller_vat_id,
        "seller_address": "Hauptstr. 1",
        "seller_post_code": "10115",
        "seller_city_name": "Berlin",
        "seller_country": "DE",
        "buyer_name": "Kino GmbH",
        "buyer_address": "Kinoweg 2",
        "buyer_post_code": "80331",
        "buyer_city_name": "Muenchen",
        "buyer_country": "DE",
        **_totals(taxes),
    }
    if not seller_vat_id:
        del fields["seller_tva_intra"]
    if iban:
        fields.update(
            seller_payment_type_code=58,
            seller_iban="DE89370400440532013000",
            seller_bic="COBADEFFXXX",
        )
    return _build(fields, taxes, lines)


def _de_line(amount, rate, label="Festpreis Film", identifier="4711-01"):
    return {
        "charge_amount": amount,
        "line_total_amount": amount,
        "tva_rate_applicable_trade_tax": rate,
        "item_name_identifier": label,
        "seller_assigned_item_identifier": identifier,
    }


def _de_tax(basis, rate):
    return basis, (basis * rate / 100).quantize(CENT), rate, "S"


@unittest.skipUnless(saxon_available(), "saxonche not installed (uv sync --group dev)")
class En16931SchematronTestCase(unittest.TestCase):
    maxDiff = None

    def assert_en16931_valid(self, fx):
        xml = fx.xml_str
        fatal = [f"{rule} : {message}" for flag, rule, message in en16931_report(xml) if flag == "fatal"]
        self.assertEqual([], fatal, f"EN 16931 schematron {VERSION}: failed rules")

    def assert_rejected(self, xml, rule):
        self.assertIn(rule, en16931_fatal_rules(xml))


class TestFrenchInvoices(En16931SchematronTestCase):
    def test_simple_invoice(self):
        fx = _fr_document(
            380, [_fr_tax(Decimal("10.73"), 10)], [_fr_line(Decimal("10.73"), Decimal("10.00"), "00335")]
        )
        self.assert_en16931_valid(fx)

    def test_several_lines_with_zero_amount(self):
        lines = [
            _fr_line(Decimal("0.00"), Decimal("10.00"), "05069"),
            _fr_line(Decimal("18.38"), Decimal("10.00"), "05068"),
            _fr_line(Decimal("152.40"), Decimal("10.00"), "05070"),
        ]
        self.assert_en16931_valid(_fr_document(380, [_fr_tax(Decimal("170.78"), 10)], lines))

    def test_several_vat_rates(self):
        lines = [
            _fr_line(Decimal("185.20"), Decimal("10.00"), "00412"),
            _fr_line(Decimal("64.15"), Decimal("10.00"), "00413"),
            _fr_line(Decimal("25.00"), Decimal("20.00"), "00414", "Frais de port"),
        ]
        taxes = [_fr_tax(Decimal("249.35"), 10), _fr_tax(Decimal("25.00"), 20)]
        self.assert_en16931_valid(_fr_document(380, taxes, lines))

    def test_minimum_guarantee_and_line_at_same_rate(self):
        """one VAT breakdown on the sum of both lines (BR-S-08 / BR-CO-17)"""
        lines = [
            _fr_line(Decimal("50.00"), Decimal("10.00"), "", "MG"),
            _fr_line(Decimal("8.81"), Decimal("10.00"), "06993"),
        ]
        self.assert_en16931_valid(_fr_document(380, [_fr_tax(Decimal("58.81"), 10)], lines))

    def test_chorus_buyer_reference_and_order(self):
        fx = _fr_document(
            380,
            [_fr_tax(Decimal("10.73"), 10)],
            [_fr_line(Decimal("10.73"), Decimal("10.00"), "00335")],
            buyer_code_service="04373 DGATL-DC-PAICT",
            buyer_bon_commande="547/070",
            buyer_engagement_number="547/070",
        )
        self.assert_en16931_valid(fx)

    def test_credit_note(self):
        lines = [
            _fr_line(Decimal("50.00"), Decimal("10.00"), "00412"),
            _fr_line(Decimal("25.00"), Decimal("20.00"), "00414", "Frais de port"),
        ]
        taxes = [_fr_tax(Decimal("50.00"), 10), _fr_tax(Decimal("25.00"), 20)]
        fx = _fr_document(
            381,
            taxes,
            lines,
            avoir_number="A260900001",
            avoir_invoice_number="260900001",
            avoir_invoice_date=_date(2026, 9, 30),
        )
        self.assert_en16931_valid(fx)


class TestGermanInvoices(En16931SchematronTestCase):
    def test_invoice(self):
        fx = _de_document(380, [_de_tax(Decimal("1000.00"), Decimal("19.00"))], [_de_line(Decimal("1000.00"), Decimal("19.00"))])
        self.assert_en16931_valid(fx)

    def test_vat_rounded_per_rate_not_per_line(self):
        lines = [_de_line(Decimal("0.05"), Decimal("19.00"), "a") for _ in range(3)]
        lines.append(_de_line(Decimal("100.00"), Decimal("7.00"), "b"))
        taxes = [_de_tax(Decimal("0.15"), Decimal("19.00")), _de_tax(Decimal("100.00"), Decimal("7.00"))]
        self.assert_en16931_valid(_de_document(380, taxes, lines))

    def test_skonto_in_payment_terms(self):
        fx = _de_document(
            380,
            [_de_tax(Decimal("100.00"), Decimal("19.00"))],
            [_de_line(Decimal("100.00"), Decimal("19.00"))],
            payment_description="#SKONTO#TAGE=14#PROZENT=3.00#\n",
        )
        self.assert_en16931_valid(fx)

    def test_credit_note_without_iban(self):
        fx = _de_document(
            381,
            [_de_tax(Decimal("20.00"), Decimal("7.00"))],
            [_de_line(Decimal("20.00"), Decimal("7.00"))],
            iban=False,
            avoir_invoice_number="2026-0042",
            avoir_invoice_date=_date(2026, 11, 25),
        )
        self.assert_en16931_valid(fx)

    def test_corrected_invoice_with_skonto(self):
        fx = _de_document(
            384,
            [_de_tax(Decimal("20.00"), Decimal("7.00"))],
            [_de_line(Decimal("20.00"), Decimal("7.00"))],
            avoir_invoice_number="2026-0042",
            avoir_invoice_date=_date(2026, 11, 25),
            payment_description="#SKONTO#TAGE=14#PROZENT=2.50#\n",
        )
        self.assert_en16931_valid(fx)


class TestSchematronRejects(En16931SchematronTestCase):
    """The validator must reject an XSD valid invoice that breaks a business rule."""

    def _valid_fr_xml(self):
        fx = _fr_document(
            380, [_fr_tax(Decimal("10.73"), 10)], [_fr_line(Decimal("10.73"), Decimal("10.00"), "00335")]
        )
        return etree.fromstring(fx.xml_str)

    def test_missing_seller_vat_id(self):
        xml = self._valid_fr_xml()
        for node in xml.xpath("//ram:SellerTradeParty/ram:SpecifiedTaxRegistration", namespaces=NS):
            node.getparent().remove(node)
        self.assert_rejected(etree.tostring(xml), "BR-S-02")

    def test_inconsistent_grand_total(self):
        xml = self._valid_fr_xml()
        grand_total = xml.xpath("//ram:GrandTotalAmount", namespaces=NS)[0]
        grand_total.text = str(Decimal(grand_total.text) + 1)
        self.assert_rejected(etree.tostring(xml), "BR-CO-15")

    def test_german_invoice_without_seller_vat_id(self):
        fx = _de_document(
            380,
            [_de_tax(Decimal("10.00"), Decimal("19.00"))],
            [_de_line(Decimal("10.00"), Decimal("19.00"))],
            seller_vat_id="",
        )
        self.assert_rejected(fx.xml_str, "BR-S-02")


if __name__ == "__main__":
    unittest.main()
