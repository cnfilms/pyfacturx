"""
CrossIndustryInvoiceBuilder: XML written for real-life French and German invoices
(tests/snapshots), and repeated blocks (0..n) written without inheriting anything.
"""

import os
import unittest
from dataclasses import replace
from decimal import Decimal

from lxml import etree

from pyfacturx.builder import CrossIndustryInvoiceBuilder
from pyfacturx.factory import FacturXFactory
from pyfacturx.levels import Level
from pyfacturx.models import Note, PaymentTerms, PostalAddress, TradeParty, TradeTax
from pyfacturx.namespaces import NSMAP
from pyfacturx.validator import XsdValidator
from pyfacturx.xml_service import serialize
from tests.en16931 import en16931_report, saxon_available
from tests.snapshots.scenarios import SCENARIOS

SNAPSHOTS_DIR = os.path.join(os.path.dirname(__file__), "snapshots", "xml")


def _normalized(xml: bytes) -> str:
    tree = etree.fromstring(xml, etree.XMLParser(remove_blank_text=True))
    return etree.tostring(tree, method="c14n").decode()


def _xsd_errors(xml: etree._Element, level: Level):
    return XsdValidator(level).errors(xml)


def _texts(xml: etree._Element, xpath: str):
    return [node.text for node in xml.xpath(xpath, namespaces=NSMAP)]


class TestSnapshotInvoices(unittest.TestCase):
    """
    Same XML as tests/snapshots/xml: the XML written by pyfacturx 3 for the same invoices, with
    its bugs on repeated blocks fixed (the v3 files were removed with the v3 code, see git history).
    """

    maxDiff = None

    def test_snapshot_xml(self):
        for name, (level, build) in SCENARIOS.items():
            with self.subTest(name):
                xml = serialize(FacturXFactory(level).builder().build(build()))
                with open(os.path.join(SNAPSHOTS_DIR, name + ".xml"), "rb") as f:
                    self.assertEqual(_normalized(f.read()), _normalized(xml))

    def test_xsd_valid(self):
        for name, (level, build) in SCENARIOS.items():
            with self.subTest(name):
                self.assertEqual(
                    [],
                    _xsd_errors(FacturXFactory(level).builder().build(build()), level),
                )

    @unittest.skipUnless(
        saxon_available(), "saxonche not installed (uv sync --group dev)"
    )
    def test_en16931_schematron_valid(self):
        for name, (level, build) in SCENARIOS.items():
            if level != Level.EN16931_FE:
                continue
            with self.subTest(name):
                xml = serialize(FacturXFactory(level).builder().build(build()))
                fatal = [
                    "%s : %s" % (rule, message)
                    for flag, rule, message in en16931_report(xml)
                    if flag == "fatal"
                ]
                self.assertEqual([], fatal)


class TestRepeatedBlocks(unittest.TestCase):
    """v3 duplicated the last written block: values leaked to the next one or were overwritten."""

    def setUp(self):
        self.invoice = SCENARIOS["fr_invoice_en16931_fe"][1]()
        self.builder = CrossIndustryInvoiceBuilder(Level.EN16931_FE)

    def test_optional_line_values_are_not_inherited(self):
        xml = self.builder.build(self.invoice)
        lines = xml.xpath("//ram:IncludedSupplyChainTradeLineItem", namespaces=NSMAP)
        descriptions = [
            _texts(line, ".//ram:SpecifiedTradeProduct/ram:Description")
            for line in lines
        ]
        self.assertEqual([["MG"], [], ["Frais de port"]], descriptions)

    def test_notes_without_subject_code(self):
        invoice = replace(self.invoice, notes=[Note("note 1"), Note("note 2", "AAB")])
        xml = self.builder.build(invoice)
        notes = xml.xpath("//ram:IncludedNote", namespaces=NSMAP)
        self.assertEqual(
            [["note 1"], ["note 2"]], [_texts(note, "ram:Content") for note in notes]
        )
        self.assertEqual(
            [[], ["AAB"]], [_texts(note, "ram:SubjectCode") for note in notes]
        )

    def test_one_vat_breakdown_per_tax(self):
        taxes = [
            TradeTax(Decimal("10"), Decimal("2"), "S", Decimal("20")),
            TradeTax(Decimal("10"), Decimal("1"), "S", Decimal("10")),
            TradeTax(Decimal("10"), Decimal("0"), "O", Decimal("0")),
        ]
        xml = self.builder.build(replace(self.invoice, taxes=taxes))
        header_taxes = "//ram:ApplicableHeaderTradeSettlement/ram:ApplicableTradeTax"
        self.assertEqual(
            ["20", "10", "0"], _texts(xml, header_taxes + "/ram:RateApplicablePercent")
        )
        self.assertEqual(
            ["S", "S", "O"], _texts(xml, header_taxes + "/ram:CategoryCode")
        )

    def test_line_count(self):
        xml = self.builder.build(self.invoice)
        self.assertEqual(
            ["1", "2", "3"],
            _texts(xml, "//ram:AssociatedDocumentLineDocument/ram:LineID"),
        )


class TestMissingValues(unittest.TestCase):
    def setUp(self):
        self.invoice = SCENARIOS["de_invoice"][1]()
        self.builder = CrossIndustryInvoiceBuilder(Level.EN16931_FE)

    def test_none_and_empty_string_are_not_written(self):
        buyer = TradeParty(
            name="Kino GmbH",
            address=PostalAddress(country_code="DE", line_one="", city=None),
        )
        xml = self.builder.build(replace(self.invoice, buyer=buyer))
        address = xml.xpath(
            "//ram:BuyerTradeParty/ram:PostalTradeAddress", namespaces=NSMAP
        )[0]
        self.assertEqual(
            ["CountryID"], [etree.QName(child).localname for child in address]
        )

    def test_empty_container_is_not_written(self):
        xml = self.builder.build(replace(self.invoice, payment_terms=PaymentTerms()))
        self.assertEqual(
            [], xml.xpath("//ram:SpecifiedTradePaymentTerms", namespaces=NSMAP)
        )

    def test_missing_required_value_is_reported_by_the_xsd(self):
        xml = self.builder.build(replace(self.invoice, number=""))
        self.assertTrue(_xsd_errors(xml, Level.EN16931_FE))


class TestLevels(unittest.TestCase):
    def test_level_from_string(self):
        self.assertEqual(Level.BASICWL, FacturXFactory("basicwl").level)
        self.assertEqual(Level.EN16931_FE, FacturXFactory("en16931_fe").builder().level)

    def test_unknown_level(self):
        with self.assertRaises(ValueError):
            FacturXFactory("minimum")

    def test_basicwl_does_not_write_what_it_cannot_carry(self):
        invoice = SCENARIOS["fr_invoice_basicwl"][1]()
        xml = CrossIndustryInvoiceBuilder(Level.BASICWL).build(invoice)
        for tag in (
            "IncludedSupplyChainTradeLineItem",
            "ShipToTradeParty",
            "AccountName",
            "PayeeSpecifiedCreditorFinancialInstitution",
            "BillingSpecifiedPeriod",
            "BusinessProcessSpecifiedDocumentContextParameter",
        ):
            self.assertEqual([], xml.xpath("//ram:" + tag, namespaces=NSMAP), tag)
        self.assertEqual(
            ["urn:factur-x.eu:1p0:basicwl"],
            _texts(xml, "//ram:GuidelineSpecifiedDocumentContextParameter/ram:ID"),
        )

    def test_currency_only_on_tax_total(self):
        """CII-DT-031: currencyID only on TaxTotalAmount (BT-110), whatever the level."""
        for name, (level, build) in SCENARIOS.items():
            with self.subTest(name):
                xml = CrossIndustryInvoiceBuilder(level).build(build())
                with_currency = [
                    etree.QName(n).localname for n in xml.xpath("//*[@currencyID]")
                ]
                self.assertEqual(["TaxTotalAmount"], with_currency)

    def test_allowance_total_written_only_when_given(self):
        invoice = SCENARIOS["de_invoice"][1]()
        path = "//ram:SpecifiedTradeSettlementHeaderMonetarySummation/ram:AllowanceTotalAmount"
        xml = CrossIndustryInvoiceBuilder(Level.EN16931_FE).build(invoice)
        self.assertEqual(["0"], _texts(xml, path))
        invoice.totals.allowance_total = None
        xml = CrossIndustryInvoiceBuilder(Level.EN16931_FE).build(invoice)
        self.assertEqual([], _texts(xml, path))

    def test_dates_and_codes(self):
        invoice = SCENARIOS["de_corrected_invoice"][1]()
        xml = CrossIndustryInvoiceBuilder(Level.EN16931_FE).build(invoice)
        self.assertEqual(["384"], _texts(xml, "//rsm:ExchangedDocument/ram:TypeCode"))
        self.assertEqual(
            ["20261125"], _texts(xml, "//ram:IssueDateTime/udt:DateTimeString")
        )
        self.assertEqual(
            ["20261120"],
            _texts(
                xml,
                "//ram:InvoiceReferencedDocument/ram:FormattedIssueDateTime/qdt:DateTimeString",
            ),
        )
        self.assertEqual(
            ["58"],
            _texts(xml, "//ram:SpecifiedTradeSettlementPaymentMeans/ram:TypeCode"),
        )

    def test_serialize_keeps_non_ascii_characters(self):
        invoice = SCENARIOS["de_invoice"][1]()
        assert invoice.buyer.address is not None
        invoice.buyer.address.city = "München"
        xml = serialize(CrossIndustryInvoiceBuilder(Level.EN16931_FE).build(invoice))
        self.assertIn("München".encode("utf-8"), xml)
        self.assertTrue(xml.startswith(b"<?xml version='1.0' encoding='UTF-8'?>"))


if __name__ == "__main__":
    unittest.main()
