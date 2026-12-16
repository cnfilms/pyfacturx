"""Entry point of the library: gives the services configured for one Factur-X level."""

from typing import Union

from facturx.builder import CrossIndustryInvoiceBuilder
from facturx.levels import Level


class FacturXFactory:
    def __init__(self, level: Union[Level, str]) -> None:
        self.level = Level(level)

    def builder(self) -> CrossIndustryInvoiceBuilder:
        return CrossIndustryInvoiceBuilder(self.level)
