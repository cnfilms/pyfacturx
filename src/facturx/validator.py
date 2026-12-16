"""XSD validation of the Factur-X XML, for one level."""

import os
from functools import lru_cache
from typing import List, Union

from lxml import etree

from facturx.levels import Level

XSD_DIR = os.path.join(os.path.dirname(__file__), "xsd")


@lru_cache(maxsize=None)
def _schema(xsd_filename: str) -> etree.XMLSchema:
    return etree.XMLSchema(etree.parse(os.path.join(XSD_DIR, xsd_filename)))


class XsdValidator:
    """
    Checks the structure of the XML against the official XSD of the level.

    The EN 16931 business rules (schematron) are not checked here: see tests/en16931.
    """

    def __init__(self, level: Level) -> None:
        self.level = level

    def errors(self, xml: Union[etree._Element, bytes]) -> List[str]:
        """XSD errors, empty when the XML is valid. Never raises on an invalid XML."""
        tree = etree.fromstring(xml) if isinstance(xml, bytes) else xml
        schema = _schema(self.level.profile.xsd_filename)
        if schema.validate(tree):
            return []
        # the path locates the error in a tree built in memory, which has no line numbers
        return ["%s: %s" % (error.path, error.message) for error in schema.error_log]  # type: ignore[attr-defined]

    def is_valid(self, xml: Union[etree._Element, bytes]) -> bool:
        return not self.errors(xml)
