"""
EN 16931 business rules (official schematron) for the Factur-X / ZUGFeRD CII XML.

The XSD only checks the structure; the BR-xx rules (seller VAT id, totals consistency,
corrected invoice...) are schematron assertions. We run the official XSLT published by the
European Commission (ConnectingEurope/eInvoicing-EN16931, ``EN16931-CII-validation.xslt``,
XSLT 2.0) with Saxon-HE as a Python wheel (``saxonche``, dev dependency, no Java needed).

Upgrade: download ``en16931-cii-<version>.zip`` from
https://github.com/ConnectingEurope/eInvoicing-EN16931/releases, replace the XSLT here and
update ``VERSION``.
"""

import functools
import os
from typing import Any, List, Tuple

from lxml import etree

VERSION = "1.3.17"
XSLT = os.path.join(os.path.dirname(__file__), "EN16931-CII-validation.xslt")
SVRL = {"svrl": "http://purl.oclc.org/dsdl/svrl"}


def saxon_available() -> bool:
    try:
        import saxonche  # noqa: F401
    except ImportError:
        return False
    return True


@functools.lru_cache(maxsize=1)
def _compiled() -> Tuple[Any, Any]:  # saxonche ships no type hints
    # local import: saxonche is a dev-only dependency
    from saxonche import PySaxonProcessor

    processor = PySaxonProcessor(license=False)
    executable = processor.new_xslt30_processor().compile_stylesheet(
        stylesheet_file=XSLT
    )
    return processor, executable  # keep the processor alive alongside the executable


def en16931_report(xml: bytes) -> List[Tuple[str, str, str]]:
    """Failed assertions: [(flag, rule id, message)], flag = fatal | warning."""
    processor, executable = _compiled()
    node = processor.parse_xml(xml_text=xml.decode("utf-8"))
    svrl = etree.fromstring(
        executable.transform_to_string(xdm_node=node).encode("utf-8")
    )
    return [
        (
            failure.get("flag"),
            failure.get("id"),
            " ".join(failure.xpath("string(svrl:text)", namespaces=SVRL).split()),
        )
        for failure in svrl.xpath("//svrl:failed-assert", namespaces=SVRL)
    ]


def en16931_fatal_rules(xml: bytes) -> List[str]:
    """Ids of the blocking rules that fail (a valid e-invoice returns [])."""
    return sorted({rule for flag, rule, _ in en16931_report(xml) if flag == "fatal"})
