"""Entry point of the library: gives the services configured for one Factur-X level."""

from typing import Union

from pyfacturx.builder import CrossIndustryInvoiceBuilder
from pyfacturx.levels import Level
from pyfacturx.validator import XsdValidator
from pyfacturx.writer import FacturXPDFWriter


class FacturXFactory:
    """
    Usage::

        factory = FacturXFactory(Level.EN16931_FE)
        xml = factory.builder().build(invoice)
        errors = factory.validator().errors(xml)
        factory.pdf_writer().write(pdf_path, xml, pdf_path, PdfMetadata.from_invoice(invoice))
    """

    def __init__(self, level: Union[Level, str]) -> None:
        self.level = Level(level)

    def builder(self) -> CrossIndustryInvoiceBuilder:
        return CrossIndustryInvoiceBuilder(self.level)

    def validator(self) -> XsdValidator:
        return XsdValidator(self.level)

    def pdf_writer(self) -> FacturXPDFWriter:
        return FacturXPDFWriter(self.level)
