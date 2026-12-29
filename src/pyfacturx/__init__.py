"""
Factur-X / ZUGFeRD invoices: Cross Industry Invoice XML embedded in a PDF/A-3.

    factory = FacturXFactory(Level.EN16931_FE)
    xml = factory.builder().build(invoice)
    errors = factory.validator().errors(xml)
    factory.pdf_writer().write(pdf_path, xml, pdf_path, PdfMetadata.from_invoice(invoice))
"""

from pyfacturx.builder import CrossIndustryInvoiceBuilder
from pyfacturx.xml_service import serialize
from pyfacturx.factory import FacturXFactory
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
from pyfacturx.reader import extract_xml
from pyfacturx.validator import XsdValidator
from pyfacturx.writer import FacturXPDFWriter, PdfMetadata

__all__ = [
    "BillingPeriod",
    "CrossIndustryInvoice",
    "CrossIndustryInvoiceBuilder",
    "DocumentTypeCode",
    "ElectronicAddress",
    "FacturXFactory",
    "FacturXPDFWriter",
    "Identifier",
    "InvoiceReference",
    "Level",
    "LineItem",
    "MonetarySummation",
    "Note",
    "PaymentMeans",
    "PaymentMeansCode",
    "PaymentTerms",
    "PdfMetadata",
    "PostalAddress",
    "ProductCharacteristic",
    "ShipToParty",
    "TradeParty",
    "TradeTax",
    "XsdValidator",
    "extract_xml",
    "serialize",
]
