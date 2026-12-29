"""Constants and type aliases shared by the facturx modules."""

import os
from typing import BinaryIO, Optional, Union

from lxml import etree

PACKAGE_DIR = os.path.dirname(__file__)

# --- XML (builder, xml_service) -------------------------------------------------------------
DATE_FORMAT_102 = "102"  # CCYYMMDD
VAT = "VAT"  # BT-118-0 / BT-151-0: always VAT in EN 16931
VAT_SCHEME_ID = "VA"

# --- XSD (validator) ------------------------------------------------------------------------
XSD_DIR = os.path.join(PACKAGE_DIR, "xsd")

# --- PDF (reader, writer) -------------------------------------------------------------------
FACTURX_FILENAME = "factur-x.xml"
CREATOR = "pyfacturx"

# sRGB profile embedded in the PDF/A-3 OutputIntent when the source PDF has none:
# - colord's sRGB (ICC v4) when installed (package colord-data), as in previous versions
# - otherwise sRGB2014.icc (ICC v2) shipped with the package. International Color Consortium:
#   "may be copied, distributed, embedded, made, used, and sold without restriction"
#   (https://registry.color.org/profile-library/#license)
SYSTEM_SRGB_ICC_PATH = "/usr/share/color/icc/colord/sRGB.icc"
SRGB_ICC_PATH = os.path.join(PACKAGE_DIR, "icc", "sRGB2014.icc")
SRGB_OUTPUT_CONDITION = "sRGB IEC61966-2.1"

XMP_EXTENSION_SCHEMA_PATH = os.path.join(
    PACKAGE_DIR, "xmp", "Factur-X_extension_schema.xmp"
)

# --- XMP namespaces (writer) ----------------------------------------------------------------
NS_X = "adobe:ns:meta/"
NS_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
NS_DC = "http://purl.org/dc/elements/1.1/"
NS_PDF = "http://ns.adobe.com/pdf/1.3/"
NS_XMP = "http://ns.adobe.com/xap/1.0/"
NS_PDFAID = "http://www.aiim.org/pdfa/ns/id/"
NS_FX = "urn:factur-x:pdfa:CrossIndustryDocument:invoice:1p0#"
NS_XML = "http://www.w3.org/XML/1998/namespace"

# --- type aliases ---------------------------------------------------------------------------
Node = Optional[etree._Element]
PdfSource = Union[str, "os.PathLike[str]", bytes, BinaryIO]
OutputTarget = Union[str, "os.PathLike[str]", BinaryIO]
