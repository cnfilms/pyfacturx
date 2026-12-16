"""
Writes a ``CrossIndustryInvoice`` as Factur-X XML.

Every XML path is written here, in the order of the XSD. Each method returns its node, or
``None`` when it has nothing to write: an empty container is never created, so the tree is
never cleaned afterwards.
"""

from datetime import date
from enum import Enum
from typing import Dict, Optional, Union

from lxml import etree

from facturx.levels import Level, LevelProfile
from facturx.models import (
    BillingPeriod,
    CrossIndustryInvoice,
    ElectronicAddress,
    Identifier,
    InvoiceReference,
    LineItem,
    MonetarySummation,
    Note,
    PaymentMeans,
    PaymentTerms,
    PostalAddress,
    ProductCharacteristic,
    ShipToParty,
    TradeParty,
    TradeTax,
)
from facturx.namespaces import NSMAP, QDT, RAM, RSM, UDT

Node = Optional[etree._Element]
DATE_FORMAT_102 = "102"  # CCYYMMDD
VAT = "VAT"  # BT-118-0 / BT-151-0: always VAT in EN 16931
VAT_SCHEME_ID = "VA"


def _ram(name: str) -> str:
    return "{%s}%s" % (RAM, name)


def _rsm(name: str) -> str:
    return "{%s}%s" % (RSM, name)


def _text(value: Union[str, int, Enum, object]) -> str:
    if isinstance(value, Enum):
        return str(value.value)
    if isinstance(value, date):
        return value.strftime("%Y%m%d")
    return str(value)


def _leaf(tag: str, value: object, attrib: Optional[Dict[str, str]] = None) -> Node:
    """Element with a text, or None when the value is missing (None or empty string)."""
    if value is None or value == "":
        return None
    element = etree.Element(tag, attrib or {})
    element.text = _text(value)
    return element


def _node(tag: str, *children: Node) -> Node:
    """Element holding the given children, or None when none of them is written."""
    written = [child for child in children if child is not None]
    if not written:
        return None
    element = etree.Element(tag)
    element.extend(written)
    return element


def _date(tag: str, value: Optional[date], namespace: str = UDT) -> Node:
    return _node(tag, _leaf("{%s}DateTimeString" % namespace, value, {"format": DATE_FORMAT_102}))


def _identifier(tag: str, identifier: Optional[Identifier]) -> Node:
    if identifier is None:
        return None
    return _leaf(tag, identifier.value, {"schemeID": identifier.scheme_id})


def serialize(xml: etree._Element) -> bytes:
    """XML bytes as embedded in the PDF."""
    return etree.tostring(xml, pretty_print=True, xml_declaration=True, encoding="UTF-8")


class CrossIndustryInvoiceBuilder:
    def __init__(self, level: Level) -> None:
        self.level = level
        self._profile: LevelProfile = level.profile

    def build(self, invoice: CrossIndustryInvoice) -> etree._Element:
        root = etree.Element(_rsm("CrossIndustryInvoice"), nsmap=NSMAP)
        for child in (
            self._document_context(invoice),
            self._exchanged_document(invoice),
            self._transaction(invoice),
        ):
            if child is not None:
                root.append(child)
        etree.cleanup_namespaces(root, top_nsmap=NSMAP, keep_ns_prefixes=list(NSMAP))
        return root

    # --- BG-2 ---------------------------------------------------------------------------------
    def _document_context(self, invoice: CrossIndustryInvoice) -> Node:
        return _node(
            _rsm("ExchangedDocumentContext"),
            _node(
                _ram("BusinessProcessSpecifiedDocumentContextParameter"),
                _leaf(_ram("ID"), invoice.business_process),
            ),
            _node(
                _ram("GuidelineSpecifiedDocumentContextParameter"),
                _leaf(_ram("ID"), self._profile.guideline_id),
            ),
        )

    def _exchanged_document(self, invoice: CrossIndustryInvoice) -> Node:
        return _node(
            _rsm("ExchangedDocument"),
            _leaf(_ram("ID"), invoice.number),
            _leaf(_ram("TypeCode"), invoice.type_code),
            _date(_ram("IssueDateTime"), invoice.issue_date),
            *(self._note(note) for note in invoice.notes),
        )

    def _note(self, note: Note) -> Node:
        return _node(
            _ram("IncludedNote"),
            _leaf(_ram("Content"), note.content),
            _leaf(_ram("SubjectCode"), note.subject_code),
        )

    def _transaction(self, invoice: CrossIndustryInvoice) -> Node:
        lines = invoice.lines if self._profile.has_lines else []
        return _node(
            _rsm("SupplyChainTradeTransaction"),
            *(self._line(line) for line in lines),
            self._agreement(invoice),
            self._delivery(invoice),
            self._settlement(invoice),
        )

    # --- BG-25: lines -------------------------------------------------------------------------
    def _line(self, line: LineItem) -> Node:
        return _node(
            _ram("IncludedSupplyChainTradeLineItem"),
            _node(_ram("AssociatedDocumentLineDocument"), _leaf(_ram("LineID"), line.line_id)),
            _node(
                _ram("SpecifiedTradeProduct"),
                _leaf(_ram("SellerAssignedID"), line.seller_assigned_id),
                _leaf(_ram("BuyerAssignedID"), line.buyer_assigned_id),
                _leaf(_ram("Name"), line.name),
                _leaf(_ram("Description"), line.description),
                *(self._characteristic(characteristic) for characteristic in line.characteristics),
            ),
            _node(
                _ram("SpecifiedLineTradeAgreement"),
                _node(_ram("NetPriceProductTradePrice"), _leaf(_ram("ChargeAmount"), line.net_price)),
            ),
            _node(
                _ram("SpecifiedLineTradeDelivery"),
                _leaf(_ram("BilledQuantity"), line.billed_quantity, {"unitCode": line.unit_code}),
            ),
            _node(
                _ram("SpecifiedLineTradeSettlement"),
                _node(
                    _ram("ApplicableTradeTax"),
                    _leaf(_ram("TypeCode"), VAT),
                    _leaf(_ram("CategoryCode"), line.vat_category_code),
                    _leaf(_ram("RateApplicablePercent"), line.vat_rate),
                ),
                _node(
                    _ram("SpecifiedTradeSettlementLineMonetarySummation"),
                    _leaf(_ram("LineTotalAmount"), line.line_total),
                ),
            ),
        )

    def _characteristic(self, characteristic: ProductCharacteristic) -> Node:
        return _node(
            _ram("ApplicableProductCharacteristic"),
            _leaf(_ram("Description"), characteristic.description),
            _leaf(_ram("Value"), characteristic.value),
        )

    # --- agreement: parties and references ----------------------------------------------------
    def _agreement(self, invoice: CrossIndustryInvoice) -> Node:
        return _node(
            _ram("ApplicableHeaderTradeAgreement"),
            _leaf(_ram("BuyerReference"), invoice.buyer_reference),
            self._party(_ram("SellerTradeParty"), invoice.seller),
            self._party(_ram("BuyerTradeParty"), invoice.buyer),
            _node(
                _ram("BuyerOrderReferencedDocument"),
                _leaf(_ram("IssuerAssignedID"), invoice.buyer_order_reference),
            ),
            _node(
                _ram("ContractReferencedDocument"),
                _leaf(_ram("IssuerAssignedID"), invoice.contract_reference),
            ),
        )

    def _party(self, tag: str, party: TradeParty) -> Node:
        return _node(
            tag,
            _identifier(_ram("GlobalID"), party.global_id),
            _leaf(_ram("Name"), party.name),
            _node(
                _ram("SpecifiedLegalOrganization"),
                _identifier(_ram("ID"), party.legal_registration),
            ),
            self._address(party.address),
            self._electronic_address(party.electronic_address),
            _node(
                _ram("SpecifiedTaxRegistration"),
                _leaf(_ram("ID"), party.vat_id, {"schemeID": VAT_SCHEME_ID}),
            ),
        )

    def _address(self, address: Optional[PostalAddress]) -> Node:
        if address is None:
            return None
        return _node(
            _ram("PostalTradeAddress"),
            _leaf(_ram("PostcodeCode"), address.post_code),
            _leaf(_ram("LineOne"), address.line_one),
            _leaf(_ram("LineTwo"), address.line_two),
            _leaf(_ram("LineThree"), address.line_three),
            _leaf(_ram("CityName"), address.city),
            _leaf(_ram("CountryID"), address.country_code),
        )

    def _electronic_address(self, address: Optional[ElectronicAddress]) -> Node:
        if address is None:
            return None
        return _node(
            _ram("URIUniversalCommunication"),
            _leaf(_ram("URIID"), address.value, {"schemeID": address.scheme_id}),
        )

    # --- delivery -----------------------------------------------------------------------------
    def _delivery(self, invoice: CrossIndustryInvoice) -> Node:
        ship_to = invoice.ship_to if self._profile.has_ship_to else None
        return _node(
            _ram("ApplicableHeaderTradeDelivery"),
            self._ship_to(ship_to),
            _node(
                _ram("ActualDeliverySupplyChainEvent"),
                _date(_ram("OccurrenceDateTime"), invoice.delivery_date),
            ),
        )

    def _ship_to(self, ship_to: Optional[ShipToParty]) -> Node:
        if ship_to is None:
            return None
        return _node(
            _ram("ShipToTradeParty"),
            _leaf(_ram("ID"), ship_to.identifier),
            _leaf(_ram("Name"), ship_to.name),
            self._address(ship_to.address),
        )

    # --- settlement ---------------------------------------------------------------------------
    def _settlement(self, invoice: CrossIndustryInvoice) -> Node:
        return _node(
            _ram("ApplicableHeaderTradeSettlement"),
            _leaf(_ram("InvoiceCurrencyCode"), invoice.currency),
            self._payment_means(invoice.payment_means),
            *(self._tax(tax) for tax in invoice.taxes),
            self._billing_period(invoice.billing_period),
            self._payment_terms(invoice.payment_terms),
            self._totals(invoice.totals, invoice.currency),
            self._preceding_invoice(invoice.preceding_invoice),
        )

    def _payment_means(self, payment_means: Optional[PaymentMeans]) -> Node:
        if payment_means is None:
            return None
        account_name = payment_means.account_name if self._profile.has_payment_account_name else None
        bic = payment_means.bic if self._profile.has_payment_bic else None
        return _node(
            _ram("SpecifiedTradeSettlementPaymentMeans"),
            _leaf(_ram("TypeCode"), payment_means.type_code),
            _node(
                _ram("PayeePartyCreditorFinancialAccount"),
                _leaf(_ram("IBANID"), payment_means.iban),
                _leaf(_ram("AccountName"), account_name),
            ),
            _node(_ram("PayeeSpecifiedCreditorFinancialInstitution"), _leaf(_ram("BICID"), bic)),
        )

    def _tax(self, tax: TradeTax) -> Node:
        return _node(
            _ram("ApplicableTradeTax"),
            _leaf(_ram("CalculatedAmount"), tax.calculated_amount),
            _leaf(_ram("TypeCode"), VAT),
            _leaf(_ram("BasisAmount"), tax.basis_amount),
            _leaf(_ram("CategoryCode"), tax.category_code),
            _leaf(_ram("RateApplicablePercent"), tax.rate),
        )

    def _billing_period(self, period: Optional[BillingPeriod]) -> Node:
        if period is None or not self._profile.has_billing_period:
            return None
        return _node(
            _ram("BillingSpecifiedPeriod"),
            _date(_ram("StartDateTime"), period.start),
            _date(_ram("EndDateTime"), period.end),
        )

    def _payment_terms(self, terms: Optional[PaymentTerms]) -> Node:
        if terms is None:
            return None
        description = terms.description if self._profile.has_payment_terms_description else None
        return _node(
            _ram("SpecifiedTradePaymentTerms"),
            _leaf(_ram("Description"), description),
            _date(_ram("DueDateDateTime"), terms.due_date),
        )

    def _totals(self, totals: MonetarySummation, currency: str) -> Node:
        return _node(
            _ram("SpecifiedTradeSettlementHeaderMonetarySummation"),
            _leaf(_ram("LineTotalAmount"), totals.line_total),
            _leaf(_ram("TaxBasisTotalAmount"), totals.tax_basis_total),
            _leaf(_ram("TaxTotalAmount"), totals.tax_total, {"currencyID": currency}),
            _leaf(_ram("GrandTotalAmount"), totals.grand_total),
            _leaf(_ram("DuePayableAmount"), totals.due_payable),
        )

    def _preceding_invoice(self, reference: Optional[InvoiceReference]) -> Node:
        if reference is None:
            return None
        return _node(
            _ram("InvoiceReferencedDocument"),
            _leaf(_ram("IssuerAssignedID"), reference.number),
            _date(_ram("FormattedIssueDateTime"), reference.issue_date, namespace=QDT),
        )
