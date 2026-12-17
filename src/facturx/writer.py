"""
Writes a Factur-X PDF/A-3: the original pages, the XML as the ``factur-x.xml`` attachment,
the XMP metadata of the level and a sRGB OutputIntent.
"""

import hashlib
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import BinaryIO, Dict, List, Union

from lxml import etree
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    IndirectObject,
    NameObject,
    NumberObject,
    create_string_object,
)

from facturx.xml_service import serialize
from facturx.levels import Level
from facturx.models import CrossIndustryInvoice, DocumentTypeCode
from facturx.reader import FACTURX_FILENAME, PdfSource, open_pdf

logger = logging.getLogger(__name__)

# sRGB profile embedded in the PDF/A-3 OutputIntent when the source PDF has none:
# - colord's sRGB (ICC v4) when installed (package colord-data), as in previous versions
# - otherwise sRGB2014.icc (ICC v2) shipped with the package. International Color Consortium:
#   "may be copied, distributed, embedded, made, used, and sold without restriction"
#   (https://registry.color.org/profile-library/#license)
SYSTEM_SRGB_ICC_PATH = "/usr/share/color/icc/colord/sRGB.icc"
SRGB_ICC_PATH = os.path.join(os.path.dirname(__file__), "icc", "sRGB2014.icc")
SRGB_OUTPUT_CONDITION = "sRGB IEC61966-2.1"

XMP_EXTENSION_SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "xmp", "Factur-X_extension_schema.xmp")
CREATOR = "pyfacturx"

NS_X = "adobe:ns:meta/"
NS_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
NS_DC = "http://purl.org/dc/elements/1.1/"
NS_PDF = "http://ns.adobe.com/pdf/1.3/"
NS_XMP = "http://ns.adobe.com/xap/1.0/"
NS_PDFAID = "http://www.aiim.org/pdfa/ns/id/"
NS_FX = "urn:factur-x:pdfa:CrossIndustryDocument:invoice:1p0#"
NS_XML = "http://www.w3.org/XML/1998/namespace"

OutputTarget = Union[str, "os.PathLike[str]", BinaryIO]


def srgb_icc_path() -> str:
    if os.path.isfile(SYSTEM_SRGB_ICC_PATH):
        return SYSTEM_SRGB_ICC_PATH
    logger.debug("%s not found, using %s", SYSTEM_SRGB_ICC_PATH, SRGB_ICC_PATH)
    return SRGB_ICC_PATH


def read_icc_profile(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


@dataclass
class PdfMetadata:
    """Document information of the PDF (Info dictionary and XMP)."""

    title: str
    author: str
    subject: str
    keywords: str

    @classmethod
    def from_invoice(cls, invoice: CrossIndustryInvoice) -> "PdfMetadata":
        document = "Refund" if invoice.type_code == DocumentTypeCode.CREDIT_NOTE else "Invoice"
        seller = invoice.seller.name or ""
        number = invoice.number or ""
        issue_date = invoice.issue_date.isoformat() if invoice.issue_date else ""
        return cls(
            title=("%s: %s %s" % (seller, document, number)).strip(": "),
            author=seller,
            subject=("Factur-X %s %s dated %s issued by %s" % (document, number, issue_date, seller)).strip(),
            keywords="%s, Factur-X" % document,
        )


class FacturXPDFWriter:
    def __init__(self, level: Level) -> None:
        self.level = level

    def write(
        self,
        pdf: PdfSource,
        xml: Union[etree._Element, bytes],
        output: OutputTarget,
        metadata: PdfMetadata,
    ) -> None:
        """
        :param pdf: the invoice PDF (path, bytes or binary file); it is read before ``output``
            is written, so both can be the same path
        :param xml: the Factur-X XML, as built by ``CrossIndustryInvoiceBuilder``
        """
        xml_bytes = serialize(xml) if isinstance(xml, etree._Element) else xml
        now = datetime.now(timezone.utc)
        source = PdfReader(open_pdf(pdf))

        writer = PdfWriter()
        writer.append_pages_from_reader(source)
        original_id = source.trailer.get("/ID")
        if original_id:
            writer._ID = original_id

        filespec = self._attach_xml(writer, xml_bytes, now)
        writer._root_object.update(
            {
                NameObject("/AF"): writer._add_object(ArrayObject([filespec])),
                NameObject("/Metadata"): self._xmp_metadata(writer, metadata, now),
                NameObject("/Names"): DictionaryObject(
                    {
                        NameObject("/EmbeddedFiles"): DictionaryObject(
                            {NameObject("/Names"): ArrayObject([create_string_object(FACTURX_FILENAME), filespec])}
                        )
                    }
                ),
                NameObject("/PageMode"): NameObject("/UseAttachments"),
                NameObject("/OutputIntents"): ArrayObject(self._output_intents(writer, source)),
            }
        )
        writer.add_metadata(self._info(metadata, now))

        if isinstance(output, (str, os.PathLike)):
            with open(output, "wb") as f:
                writer.write(f)
        else:
            writer.write(output)

    @staticmethod
    def _attach_xml(writer: PdfWriter, xml: bytes, now: datetime) -> IndirectObject:
        file_entry = DecodedStreamObject()
        file_entry.set_data(xml)
        file_entry.update(
            {
                NameObject("/Type"): NameObject("/EmbeddedFile"),
                NameObject("/Subtype"): NameObject("/text/xml"),
                NameObject("/Params"): DictionaryObject(
                    {
                        NameObject("/CheckSum"): create_string_object(hashlib.md5(xml).hexdigest()),
                        NameObject("/ModDate"): create_string_object(_pdf_date(now)),
                        NameObject("/Size"): NumberObject(len(xml)),
                    }
                ),
            }
        )
        file_entry_obj = writer._add_object(file_entry)
        filename = create_string_object(FACTURX_FILENAME)
        return writer._add_object(
            DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Filespec"),
                    NameObject("/AFRelationship"): NameObject("/Data"),
                    NameObject("/Desc"): create_string_object("Factur-X Invoice"),
                    NameObject("/F"): filename,
                    NameObject("/UF"): filename,
                    NameObject("/EF"): DictionaryObject(
                        {NameObject("/F"): file_entry_obj, NameObject("/UF"): file_entry_obj}
                    ),
                }
            )
        )

    @staticmethod
    def _output_intents(writer: PdfWriter, source: PdfReader) -> List[IndirectObject]:
        """The OutputIntents of the source PDF, or a sRGB one (required by PDF/A-3)."""
        intents = []
        for intent in source.root_object.get("/OutputIntents", []):
            intent_dict = intent.get_object()
            profile = writer._add_object(intent_dict["/DestOutputProfile"].get_object())
            intent_dict[NameObject("/DestOutputProfile")] = profile
            intents.append(writer._add_object(intent_dict))
        if intents:
            return intents

        icc_stream = DecodedStreamObject()
        icc_stream.set_data(read_icc_profile(srgb_icc_path()))
        icc_stream[NameObject("/N")] = NumberObject(3)  # RGB
        return [
            writer._add_object(
                DictionaryObject(
                    {
                        NameObject("/Type"): NameObject("/OutputIntent"),
                        NameObject("/S"): NameObject("/GTS_PDFA1"),
                        NameObject("/OutputConditionIdentifier"): create_string_object(SRGB_OUTPUT_CONDITION),
                        NameObject("/Info"): create_string_object(SRGB_OUTPUT_CONDITION),
                        NameObject("/DestOutputProfile"): writer._add_object(icc_stream),
                    }
                )
            )
        ]

    @staticmethod
    def _info(metadata: PdfMetadata, now: datetime) -> Dict[str, str]:
        return {
            "/Author": metadata.author,
            "/CreationDate": _pdf_date(now),
            "/Creator": CREATOR,
            "/Keywords": metadata.keywords,
            "/ModDate": _pdf_date(now),
            "/Subject": metadata.subject,
            "/Title": metadata.title,
        }

    def _xmp_metadata(self, writer: PdfWriter, metadata: PdfMetadata, now: datetime) -> IndirectObject:
        stream = DecodedStreamObject()
        stream.set_data(self._xmp(metadata, now))
        stream.update({NameObject("/Type"): NameObject("/Metadata"), NameObject("/Subtype"): NameObject("/XML")})
        return writer._add_object(stream)

    def _xmp(self, metadata: PdfMetadata, now: datetime) -> bytes:
        root = etree.Element("{%s}xmpmeta" % NS_X, nsmap={"x": NS_X})
        rdf = etree.SubElement(root, "{%s}RDF" % NS_RDF, nsmap={"rdf": NS_RDF})

        pdfaid = _xmp_description(rdf, "pdfaid", NS_PDFAID)
        etree.SubElement(pdfaid, "{%s}part" % NS_PDFAID).text = "3"
        etree.SubElement(pdfaid, "{%s}conformance" % NS_PDFAID).text = "B"

        dc = _xmp_description(rdf, "dc", NS_DC)
        _xmp_alt(etree.SubElement(dc, "{%s}title" % NS_DC), metadata.title)
        creator_seq = etree.SubElement(etree.SubElement(dc, "{%s}creator" % NS_DC), "{%s}Seq" % NS_RDF)
        etree.SubElement(creator_seq, "{%s}li" % NS_RDF).text = metadata.author
        _xmp_alt(etree.SubElement(dc, "{%s}description" % NS_DC), metadata.subject)

        pdf = _xmp_description(rdf, "pdf", NS_PDF)
        etree.SubElement(pdf, "{%s}Producer" % NS_PDF).text = "pypdf"

        xmp = _xmp_description(rdf, "xmp", NS_XMP)
        etree.SubElement(xmp, "{%s}CreatorTool" % NS_XMP).text = CREATOR
        etree.SubElement(xmp, "{%s}CreateDate" % NS_XMP).text = _xmp_date(now)
        etree.SubElement(xmp, "{%s}ModifyDate" % NS_XMP).text = _xmp_date(now)

        rdf.append(_xmp_extension_schema())
        facturx = _xmp_description(rdf, "fx", NS_FX)
        facturx.set("{%s}ConformanceLevel" % NS_FX, self.level.profile.xmp_conformance_level)
        facturx.set("{%s}DocumentFileName" % NS_FX, FACTURX_FILENAME)
        facturx.set("{%s}DocumentType" % NS_FX, "INVOICE")
        facturx.set("{%s}Version" % NS_FX, "1.0")

        body = etree.tostring(root, pretty_print=True, encoding="UTF-8", xml_declaration=False)
        return '<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>'.encode("utf-8") + body + b'<?xpacket end="w"?>'


def _pdf_date(value: datetime) -> str:
    return value.strftime("D:%Y%m%d%H%M%S+00'00'")


def _xmp_date(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%S+00:00")


def _xmp_description(rdf: etree._Element, prefix: str, namespace: str) -> etree._Element:
    description = etree.SubElement(rdf, "{%s}Description" % NS_RDF, nsmap={prefix: namespace})
    description.set("{%s}about" % NS_RDF, "")
    return description


def _xmp_alt(parent: etree._Element, text: str) -> None:
    li = etree.SubElement(etree.SubElement(parent, "{%s}Alt" % NS_RDF), "{%s}li" % NS_RDF)
    li.text = text
    li.set("{%s}lang" % NS_XML, "x-default")


def _xmp_extension_schema() -> etree._Element:
    """PDF/A extension schema description of the Factur-X XMP properties (required by PDF/A-3)."""
    descriptions = etree.parse(XMP_EXTENSION_SCHEMA_PATH).getroot().findall("{%s}Description" % NS_RDF)
    return descriptions[1]
