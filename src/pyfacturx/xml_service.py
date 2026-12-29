"""
Helpers that create the Cross Industry Invoice XML elements.

Each helper returns its element, or ``None`` when it has nothing to write: an empty container
is never created, so the tree is never cleaned afterwards.
"""

from datetime import date
from enum import Enum
from typing import Optional, Union

from lxml import etree

from pyfacturx.constants import DATE_FORMAT_102, Node
from pyfacturx.models import Identifier
from pyfacturx.namespaces import RAM, RSM, UDT


def ram(name: str) -> str:
    """Qualified tag in the ReusableAggregateBusinessInformationEntity namespace."""
    return "{%s}%s" % (RAM, name)


def rsm(name: str) -> str:
    """Qualified tag in the CrossIndustryInvoice namespace."""
    return "{%s}%s" % (RSM, name)


def text(value: Union[str, int, Enum, object]) -> str:
    """Text of an element: enum value, date as CCYYMMDD, otherwise ``str(value)``."""
    if isinstance(value, Enum):
        return str(value.value)
    if isinstance(value, date):
        return value.strftime("%Y%m%d")
    return str(value)


def leaf(tag: str, value: object, attrib: Optional[dict[str, str]] = None) -> Node:
    """Element with a text, or None when the value is missing (None or empty string)."""
    if value is None or value == "":
        return None
    element = etree.Element(tag, attrib or {})
    element.text = text(value)
    return element


def node(tag: str, *children: Node) -> Node:
    """Element holding the given children, or None when none of them is written."""
    written = [child for child in children if child is not None]
    if not written:
        return None
    element = etree.Element(tag)
    element.extend(written)
    return element


def date_node(tag: str, value: Optional[date], namespace: str = UDT) -> Node:
    """Date element holding a DateTimeString in format 102, or None without a date."""
    return node(
        tag, leaf("{%s}DateTimeString" % namespace, value, {"format": DATE_FORMAT_102})
    )


def identifier(tag: str, value: Optional[Identifier]) -> Node:
    """Identifier element with its schemeID, or None without an identifier."""
    if value is None:
        return None
    return leaf(tag, value.value, {"schemeID": value.scheme_id})


def serialize(xml: etree._Element) -> bytes:
    """XML bytes as embedded in the PDF."""
    return etree.tostring(
        xml, pretty_print=True, xml_declaration=True, encoding="UTF-8"
    )
