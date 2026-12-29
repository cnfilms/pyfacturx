"""
Writes a ``CrossIndustryInvoice`` as Factur-X XML.

Every XML path is written here, in the order of the XSD. Each method returns its node, or
``None`` when it has nothing to write (see ``facturx.xml_service``).
"""

from typing import Optional

from lxml import etree

from pyfacturx.constants import VAT, VAT_SCHEME_ID, Node
from pyfacturx.levels import Level, LevelProfile
from pyfacturx.models import (
    BillingPeriod,
    CrossIndustryInvoice,
    ElectronicAddress,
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
from pyfacturx.namespaces import NSMAP, QDT
from pyfacturx.xml_service import date_node, identifier, leaf, node, ram, rsm


class CrossIndustryInvoiceBuilder:
    def __init__(self, level: Level) -> None:
        self.level = level
        self._profile: LevelProfile = level.profile

    def build(self, invoice: CrossIndustryInvoice) -> etree._Element:
        root = etree.Element(rsm("CrossIndustryInvoice"), nsmap=NSMAP)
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
        return node(
            rsm("ExchangedDocumentContext"),
            node(
                ram("BusinessProcessSpecifiedDocumentContextParameter"),
                leaf(ram("ID"), invoice.business_process),
            ),
            node(
                ram("GuidelineSpecifiedDocumentContextParameter"),
                leaf(ram("ID"), self._profile.guideline_id),
            ),
        )

    def _exchanged_document(self, invoice: CrossIndustryInvoice) -> Node:
        return node(
            rsm("ExchangedDocument"),
            leaf(ram("ID"), invoice.number),
            leaf(ram("TypeCode"), invoice.type_code),
            date_node(ram("IssueDateTime"), invoice.issue_date),
            *(self._note(note) for note in invoice.notes),
        )

    def _note(self, note: Note) -> Node:
        return node(
            ram("IncludedNote"),
            leaf(ram("Content"), note.content),
            leaf(ram("SubjectCode"), note.subject_code),
        )

    def _transaction(self, invoice: CrossIndustryInvoice) -> Node:
        lines = invoice.lines if self._profile.has_lines else []
        return node(
            rsm("SupplyChainTradeTransaction"),
            *(self._line(line) for line in lines),
            self._agreement(invoice),
            self._delivery(invoice),
            self._settlement(invoice),
        )

    # --- BG-25: lines -------------------------------------------------------------------------
    def _line(self, line: LineItem) -> Node:
        return node(
            ram("IncludedSupplyChainTradeLineItem"),
            node(
                ram("AssociatedDocumentLineDocument"), leaf(ram("LineID"), line.line_id)
            ),
            node(
                ram("SpecifiedTradeProduct"),
                leaf(ram("SellerAssignedID"), line.seller_assigned_id),
                leaf(ram("BuyerAssignedID"), line.buyer_assigned_id),
                leaf(ram("Name"), line.name),
                leaf(ram("Description"), line.description),
                *(
                    self._characteristic(characteristic)
                    for characteristic in line.characteristics
                ),
            ),
            node(
                ram("SpecifiedLineTradeAgreement"),
                node(
                    ram("NetPriceProductTradePrice"),
                    leaf(ram("ChargeAmount"), line.net_price),
                ),
            ),
            node(
                ram("SpecifiedLineTradeDelivery"),
                leaf(
                    ram("BilledQuantity"),
                    line.billed_quantity,
                    {"unitCode": line.unit_code},
                ),
            ),
            node(
                ram("SpecifiedLineTradeSettlement"),
                node(
                    ram("ApplicableTradeTax"),
                    leaf(ram("TypeCode"), VAT),
                    leaf(ram("CategoryCode"), line.vat_category_code),
                    leaf(ram("RateApplicablePercent"), line.vat_rate),
                ),
                node(
                    ram("SpecifiedTradeSettlementLineMonetarySummation"),
                    leaf(ram("LineTotalAmount"), line.line_total),
                ),
            ),
        )

    def _characteristic(self, characteristic: ProductCharacteristic) -> Node:
        return node(
            ram("ApplicableProductCharacteristic"),
            leaf(ram("Description"), characteristic.description),
            leaf(ram("Value"), characteristic.value),
        )

    # --- agreement: parties and references ----------------------------------------------------
    def _agreement(self, invoice: CrossIndustryInvoice) -> Node:
        return node(
            ram("ApplicableHeaderTradeAgreement"),
            leaf(ram("BuyerReference"), invoice.buyer_reference),
            self._party(ram("SellerTradeParty"), invoice.seller),
            self._party(ram("BuyerTradeParty"), invoice.buyer),
            node(
                ram("BuyerOrderReferencedDocument"),
                leaf(ram("IssuerAssignedID"), invoice.buyer_order_reference),
            ),
            node(
                ram("ContractReferencedDocument"),
                leaf(ram("IssuerAssignedID"), invoice.contract_reference),
            ),
        )

    def _party(self, tag: str, party: TradeParty) -> Node:
        return node(
            tag,
            identifier(ram("GlobalID"), party.global_id),
            leaf(ram("Name"), party.name),
            node(
                ram("SpecifiedLegalOrganization"),
                identifier(ram("ID"), party.legal_registration),
            ),
            self._address(party.address),
            self._electronic_address(party.electronic_address),
            node(
                ram("SpecifiedTaxRegistration"),
                leaf(ram("ID"), party.vat_id, {"schemeID": VAT_SCHEME_ID}),
            ),
        )

    def _address(self, address: Optional[PostalAddress]) -> Node:
        if address is None:
            return None
        return node(
            ram("PostalTradeAddress"),
            leaf(ram("PostcodeCode"), address.post_code),
            leaf(ram("LineOne"), address.line_one),
            leaf(ram("LineTwo"), address.line_two),
            leaf(ram("LineThree"), address.line_three),
            leaf(ram("CityName"), address.city),
            leaf(ram("CountryID"), address.country_code),
        )

    def _electronic_address(self, address: Optional[ElectronicAddress]) -> Node:
        if address is None:
            return None
        return node(
            ram("URIUniversalCommunication"),
            leaf(ram("URIID"), address.value, {"schemeID": address.scheme_id}),
        )

    # --- delivery -----------------------------------------------------------------------------
    def _delivery(self, invoice: CrossIndustryInvoice) -> Node:
        ship_to = invoice.ship_to if self._profile.has_ship_to else None
        return node(
            ram("ApplicableHeaderTradeDelivery"),
            self._ship_to(ship_to),
            node(
                ram("ActualDeliverySupplyChainEvent"),
                date_node(ram("OccurrenceDateTime"), invoice.delivery_date),
            ),
        )

    def _ship_to(self, ship_to: Optional[ShipToParty]) -> Node:
        if ship_to is None:
            return None
        return node(
            ram("ShipToTradeParty"),
            leaf(ram("ID"), ship_to.identifier),
            leaf(ram("Name"), ship_to.name),
            self._address(ship_to.address),
        )

    # --- settlement ---------------------------------------------------------------------------
    def _settlement(self, invoice: CrossIndustryInvoice) -> Node:
        return node(
            ram("ApplicableHeaderTradeSettlement"),
            leaf(ram("InvoiceCurrencyCode"), invoice.currency),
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
        account_name = (
            payment_means.account_name
            if self._profile.has_payment_account_name
            else None
        )
        bic = payment_means.bic if self._profile.has_payment_bic else None
        return node(
            ram("SpecifiedTradeSettlementPaymentMeans"),
            leaf(ram("TypeCode"), payment_means.type_code),
            node(
                ram("PayeePartyCreditorFinancialAccount"),
                leaf(ram("IBANID"), payment_means.iban),
                leaf(ram("AccountName"), account_name),
            ),
            node(
                ram("PayeeSpecifiedCreditorFinancialInstitution"),
                leaf(ram("BICID"), bic),
            ),
        )

    def _tax(self, tax: TradeTax) -> Node:
        return node(
            ram("ApplicableTradeTax"),
            leaf(ram("CalculatedAmount"), tax.calculated_amount),
            leaf(ram("TypeCode"), VAT),
            leaf(ram("BasisAmount"), tax.basis_amount),
            leaf(ram("CategoryCode"), tax.category_code),
            leaf(ram("RateApplicablePercent"), tax.rate),
        )

    def _billing_period(self, period: Optional[BillingPeriod]) -> Node:
        if period is None or not self._profile.has_billing_period:
            return None
        return node(
            ram("BillingSpecifiedPeriod"),
            date_node(ram("StartDateTime"), period.start),
            date_node(ram("EndDateTime"), period.end),
        )

    def _payment_terms(self, terms: Optional[PaymentTerms]) -> Node:
        if terms is None:
            return None
        description = (
            terms.description if self._profile.has_payment_terms_description else None
        )
        return node(
            ram("SpecifiedTradePaymentTerms"),
            leaf(ram("Description"), description),
            date_node(ram("DueDateDateTime"), terms.due_date),
        )

    def _totals(self, totals: MonetarySummation, currency: str) -> Node:
        return node(
            ram("SpecifiedTradeSettlementHeaderMonetarySummation"),
            leaf(ram("LineTotalAmount"), totals.line_total),
            leaf(ram("AllowanceTotalAmount"), totals.allowance_total),
            leaf(ram("TaxBasisTotalAmount"), totals.tax_basis_total),
            # CII-DT-031: currencyID only on the VAT total (BT-110), never on the other amounts
            leaf(ram("TaxTotalAmount"), totals.tax_total, {"currencyID": currency}),
            leaf(ram("GrandTotalAmount"), totals.grand_total),
            leaf(ram("DuePayableAmount"), totals.due_payable),
        )

    def _preceding_invoice(self, reference: Optional[InvoiceReference]) -> Node:
        if reference is None:
            return None
        return node(
            ram("InvoiceReferencedDocument"),
            leaf(ram("IssuerAssignedID"), reference.number),
            date_node(
                ram("FormattedIssueDateTime"), reference.issue_date, namespace=QDT
            ),
        )
