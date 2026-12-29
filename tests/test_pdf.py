"""Factur-X PDF/A-3: writing (FacturXPDFWriter), reading (extract_xml) and XSD validation."""

import os
import shutil
import tempfile
import unittest
from dataclasses import replace
from io import BytesIO
from unittest import mock

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    PdfObject,
    StreamObject,
    create_string_object,
)

from pyfacturx.constants import SRGB_ICC_PATH, SYSTEM_SRGB_ICC_PATH
from pyfacturx.factory import FacturXFactory
from pyfacturx.levels import Level
from pyfacturx.models import DocumentTypeCode
from pyfacturx.reader import extract_xml
from pyfacturx.writer import PdfMetadata, srgb_icc_path
from pyfacturx.xml_service import serialize
from tests.snapshots.scenarios import SCENARIOS

SAMPLES_DIR = os.path.join(os.path.dirname(__file__), "sample_invoices")


def _dict(obj: PdfObject) -> DictionaryObject:
    """pypdf types every PDF value as PdfObject: resolve and narrow it."""
    value = obj.get_object()
    assert isinstance(value, DictionaryObject)
    return value


def _array(obj: PdfObject) -> ArrayObject:
    value = obj.get_object()
    assert isinstance(value, ArrayObject)
    return value


def _stream_data(obj: PdfObject) -> bytes:
    value = obj.get_object()
    assert isinstance(value, StreamObject)
    return value.get_data()


def _root(pdf: str) -> DictionaryObject:
    return PdfReader(pdf).root_object


NO_EMBEDDED_DATA = os.path.join(SAMPLES_DIR, "no_embedded_data.pdf")


def _pdf_with_output_intent() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    profile = DecodedStreamObject()
    profile.set_data(b"original icc profile")
    intent = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/OutputIntent"),
            NameObject("/S"): NameObject("/GTS_PDFA1"),
            NameObject("/OutputConditionIdentifier"): create_string_object("original"),
            NameObject("/DestOutputProfile"): writer._add_object(profile),
        }
    )
    writer._root_object[NameObject("/OutputIntents")] = ArrayObject(
        [writer._add_object(intent)]
    )
    pdf = BytesIO()
    writer.write(pdf)
    return pdf.getvalue()


class TestXsdValidator(unittest.TestCase):
    def test_valid(self):
        level, build = SCENARIOS["de_invoice"]
        factory = FacturXFactory(level)
        xml = factory.builder().build(build())
        self.assertEqual([], factory.validator().errors(xml))
        self.assertTrue(factory.validator().is_valid(serialize(xml)))

    def test_invalid_does_not_raise(self):
        level, build = SCENARIOS["de_invoice"]
        factory = FacturXFactory(level)
        xml = factory.builder().build(replace(build(), number=""))
        errors = factory.validator().errors(xml)
        self.assertEqual(1, len(errors))
        self.assertIn("ExchangedDocument", errors[0])
        self.assertFalse(factory.validator().is_valid(xml))

    def test_validated_against_the_xsd_of_the_level(self):
        """An EN 16931 invoice (with lines) is not a valid BASIC WL invoice."""
        level, build = SCENARIOS["fr_invoice_en16931_fe"]
        xml = FacturXFactory(level).builder().build(build())
        self.assertTrue(FacturXFactory(Level.BASICWL).validator().errors(xml))


class TestReader(unittest.TestCase):
    def test_pdf_without_xml(self):
        self.assertIsNone(extract_xml(NO_EMBEDDED_DATA))

    def test_pdf_with_xml(self):
        for source in (
            "embedded_data.pdf",
            "Facture_FR_MINIMUM.pdf",
            "Facture_FR_BASIC.pdf",
            "Facture_FR_EN16931.pdf",
        ):
            with self.subTest(source):
                xml = extract_xml(os.path.join(SAMPLES_DIR, source))
                assert xml is not None
                self.assertIn(b"CrossIndustryInvoice", xml)

    def test_sources(self):
        path = os.path.join(SAMPLES_DIR, "embedded_data.pdf")
        with open(path, "rb") as f:
            content = f.read()
        expected = extract_xml(path)
        self.assertEqual(expected, extract_xml(content))
        self.assertEqual(expected, extract_xml(BytesIO(content)))


class TestPdfWriter(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.output = os.path.join(self.tmp_dir, "facturx.pdf")
        level, build = SCENARIOS["fr_invoice_en16931_fe"]
        self.invoice = build()
        self.factory = FacturXFactory(level)
        self.xml = self.factory.builder().build(self.invoice)

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _write(self, pdf=NO_EMBEDDED_DATA, output=None):
        output = output or self.output
        self.factory.pdf_writer().write(
            pdf, self.xml, output, PdfMetadata.from_invoice(self.invoice)
        )

    def test_write_pdf(self):
        self._write()

        reader = PdfReader(self.output)
        self.assertEqual(len(PdfReader(NO_EMBEDDED_DATA).pages), len(reader.pages))
        self.assertEqual(["factur-x.xml"], list(reader.attachments))
        self.assertEqual(serialize(self.xml), extract_xml(self.output))

        root = reader.root_object
        self.assertEqual("/UseAttachments", root["/PageMode"])
        file_spec = _dict(_array(root["/AF"])[0])
        self.assertEqual("factur-x.xml", file_spec["/F"])
        self.assertEqual("/Data", file_spec["/AFRelationship"])

        # PDF/A-3: OutputIntent built from the sRGB profile (system one or shipped one)
        output_intent = _dict(_array(root["/OutputIntents"])[0])
        self.assertEqual("/GTS_PDFA1", output_intent["/S"])
        self.assertEqual(
            "sRGB IEC61966-2.1", output_intent["/OutputConditionIdentifier"]
        )
        with open(srgb_icc_path(), "rb") as f:
            self.assertEqual(
                f.read(), _stream_data(output_intent["/DestOutputProfile"])
            )

        # XMP: Factur-X extension schema with the conformance level
        xmp = _stream_data(root["/Metadata"])
        self.assertIn(b'fx:ConformanceLevel="EN 16931"', xmp)
        self.assertIn(b'fx:DocumentFileName="factur-x.xml"', xmp)
        self.assertIn(b"pdfaExtension:schemas", xmp)

        metadata = reader.metadata
        assert metadata is not None
        self.assertEqual("FOURNISSEUR TEST: Invoice 260900001", metadata.title)
        self.assertEqual("FOURNISSEUR TEST", metadata.author)

    def test_basicwl_conformance_level(self):
        level, build = SCENARIOS["fr_invoice_basicwl"]
        factory = FacturXFactory(level)
        invoice = build()
        factory.pdf_writer().write(
            NO_EMBEDDED_DATA,
            factory.builder().build(invoice),
            self.output,
            PdfMetadata.from_invoice(invoice),
        )
        xmp = _stream_data(_root(self.output)["/Metadata"])
        self.assertIn(b'fx:ConformanceLevel="BASIC WL"', xmp)

    def test_overwrite_the_source_pdf(self):
        """The invoice PDF is usually rewritten in place."""
        shutil.copy(NO_EMBEDDED_DATA, self.output)
        self._write(pdf=self.output, output=self.output)
        self.assertEqual(serialize(self.xml), extract_xml(self.output))

    def test_write_to_binary_file(self):
        output = BytesIO()
        self._write(output=output)
        self.assertEqual(serialize(self.xml), extract_xml(output.getvalue()))

    def test_credit_note_metadata(self):
        invoice = replace(
            self.invoice, type_code=DocumentTypeCode.CREDIT_NOTE, number="A1"
        )
        metadata = PdfMetadata.from_invoice(invoice)
        self.assertEqual("FOURNISSEUR TEST: Refund A1", metadata.title)
        self.assertEqual(
            "Factur-X Refund A1 dated 2026-09-30 issued by FOURNISSEUR TEST",
            metadata.subject,
        )

    def test_srgb_profile_is_shipped(self):
        with open(SRGB_ICC_PATH, "rb") as f:
            header = f.read(128)
        self.assertEqual(b"acsp", header[36:40])  # ICC profile signature
        self.assertEqual(2, header[8])  # ICC v2
        self.assertEqual(b"RGB ", header[16:20])

    def test_srgb_profile_prefers_system_colord_profile(self):
        with mock.patch("pyfacturx.writer.os.path.isfile", return_value=True):
            self.assertEqual(SYSTEM_SRGB_ICC_PATH, srgb_icc_path())

    def test_srgb_profile_falls_back_to_shipped_profile(self):
        with mock.patch(
            "pyfacturx.writer.SYSTEM_SRGB_ICC_PATH",
            os.path.join(self.tmp_dir, "missing.icc"),
        ):
            self.assertEqual(SRGB_ICC_PATH, srgb_icc_path())
            self._write()

        output_intent = _dict(_array(_root(self.output)["/OutputIntents"])[0])
        with open(SRGB_ICC_PATH, "rb") as f:
            self.assertEqual(
                f.read(), _stream_data(output_intent["/DestOutputProfile"])
            )

    def test_keeps_original_output_intent(self):
        with mock.patch("pyfacturx.writer.read_icc_profile") as read_icc_profile:
            self._write(pdf=_pdf_with_output_intent())
        read_icc_profile.assert_not_called()

        output_intents = _array(_root(self.output)["/OutputIntents"])
        self.assertEqual(1, len(output_intents))
        profile = _dict(output_intents[0])["/DestOutputProfile"]
        self.assertEqual(b"original icc profile", _stream_data(profile))


if __name__ == "__main__":
    unittest.main()
