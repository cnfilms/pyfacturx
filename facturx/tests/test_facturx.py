import os
import shutil
import tempfile
import unittest
from datetime import datetime
from io import BytesIO
from unittest import mock

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, NameObject

from facturx.facturx import *
from facturx.pdfwriter import SRGB_ICC_PATH, SYSTEM_SRGB_ICC_PATH, srgb_icc_path
from facturx.utils.writer_utils import create_output_intent


class TestReading(unittest.TestCase):
    def discover_files(self):
        self.test_files_dir = os.path.join(os.path.dirname(__file__), 'sample_invoices')
        self.test_files = os.listdir(self.test_files_dir)

    def test_from_file(self):
        self.discover_files()
        for file in self.test_files:
            file_path = os.path.join(self.test_files_dir, file)
            FacturX(file_path)

    # returning file path for a specific file in 'sample_invoices'
    def find_file(self, file_name):
        self.discover_files()
        for file in self.test_files:
            if file == file_name:
                file_path = os.path.join(self.test_files_dir, file)
                return file_path

    # def test_input_error(self):
    #     with self.assertRaises(TypeError) as context:
    #         FacturX('non-existant.pdf')

    def test_file_without_embedded_data(self):
        file_path = self.find_file('no_embedded_data.pdf')
        self.assertEqual(FacturX(file_path)._xml_from_file(file_path), None)

    def test_file_embedded_data(self, file_name='embedded_data.pdf'):
        file_path = self.find_file(file_name)
        self.assertTrue(FacturX(file_path)._xml_from_file(file_path) is not None, "The PDF file has no embedded file")


class TestWritePdf(unittest.TestCase):
    """Write a Factur-X PDF/A-3 and read it back"""

    def setUp(self):
        self.test_files_dir = os.path.join(os.path.dirname(__file__), 'sample_invoices')
        self.tmp_dir = tempfile.mkdtemp()
        self.output = os.path.join(self.tmp_dir, 'facturx.pdf')

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _facturx(self, pdf):
        factx = FacturX(pdf, level='en16931_fe')
        factx['invoice_number'] = 'INV-2026-001'
        factx['type'] = 380
        factx['date'] = datetime(2026, 12, 15)
        factx['date_delivery'] = datetime(2026, 12, 15)
        factx['seller_name'] = 'Seller SAS'
        factx['buyer_name'] = 'Buyer SARL'
        factx['amount_total'] = '120.00'
        return factx

    def _pdf_with_output_intent(self):
        writer = PdfWriter()
        writer.add_blank_page(width=595, height=842)
        output_intent = create_output_intent(writer, b'original icc profile')
        writer._root_object[NameObject('/OutputIntents')] = ArrayObject([output_intent])
        pdf = BytesIO()
        writer.write(pdf)
        pdf.seek(0)
        return pdf

    def test_write_pdf(self):
        source = os.path.join(self.test_files_dir, 'no_embedded_data.pdf')
        nb_pages = len(PdfReader(source).pages)
        factx = self._facturx(source)

        self.assertTrue(factx.write_pdf(self.output))

        reader = PdfReader(self.output)
        self.assertEqual(nb_pages, len(reader.pages))
        self.assertEqual(['factur-x.xml'], list(reader.attachments))
        self.assertEqual(factx.xml_str, reader.attachments['factur-x.xml'][0])

        root = reader.trailer['/Root']
        self.assertEqual('/UseAttachments', root['/PageMode'])
        self.assertEqual('factur-x.xml', root['/AF'][0].get_object()['/F'])
        self.assertEqual('/Data', root['/AF'][0].get_object()['/AFRelationship'])

        # PDF/A-3: OutputIntent built from the sRGB profile (system one or shipped one)
        output_intent = root['/OutputIntents'][0].get_object()
        self.assertEqual('/GTS_PDFA1', output_intent['/S'])
        self.assertEqual('sRGB IEC61966-2.1', output_intent['/OutputConditionIdentifier'])
        with open(srgb_icc_path(), 'rb') as f:
            self.assertEqual(f.read(), output_intent['/DestOutputProfile'].get_object().get_data())

        # XMP: Factur-X extension schema with the conformance level of the flavor
        xmp = root['/Metadata'].get_object().get_data()
        self.assertIn(b'EN 16931', xmp)
        self.assertIn(b'factur-x.xml', xmp)

        self.assertEqual('Seller SAS: Invoice INV-2026-001', reader.metadata.title)
        self.assertEqual('Seller SAS', reader.metadata.author)

        # read back
        written = FacturX(self.output)
        self.assertEqual('INV-2026-001', written['invoice_number'])
        self.assertEqual('380', written['type'])
        self.assertEqual(datetime(2026, 12, 15), written['date'])
        self.assertEqual('Seller SAS', written['seller_name'])
        self.assertEqual('Buyer SARL', written['buyer_name'])
        self.assertEqual('120.00', written['amount_total'])

    def test_srgb_profile_is_shipped(self):
        with open(SRGB_ICC_PATH, 'rb') as f:
            header = f.read(128)
        self.assertEqual(b'acsp', header[36:40])  # ICC profile signature
        self.assertEqual(2, header[8])  # ICC v2
        self.assertEqual(b'RGB ', header[16:20])

    def test_srgb_profile_prefers_system_colord_profile(self):
        with mock.patch('facturx.pdfwriter.os.path.isfile', return_value=True):
            self.assertEqual(SYSTEM_SRGB_ICC_PATH, srgb_icc_path())

    def test_srgb_profile_falls_back_to_shipped_profile(self):
        with mock.patch('facturx.pdfwriter.SYSTEM_SRGB_ICC_PATH', os.path.join(self.tmp_dir, 'missing.icc')):
            self.assertEqual(SRGB_ICC_PATH, srgb_icc_path())
            self._facturx(os.path.join(self.test_files_dir, 'no_embedded_data.pdf')).write_pdf(self.output)

        output_intent = PdfReader(self.output).trailer['/Root']['/OutputIntents'][0].get_object()
        with open(SRGB_ICC_PATH, 'rb') as f:
            self.assertEqual(f.read(), output_intent['/DestOutputProfile'].get_object().get_data())

    def test_write_pdf_keeps_original_output_intent(self):
        factx = self._facturx(self._pdf_with_output_intent())

        with mock.patch('facturx.pdfwriter.read_icc_profile') as read_icc_profile:
            factx.write_pdf(self.output)
        read_icc_profile.assert_not_called()

        output_intents = PdfReader(self.output).trailer['/Root']['/OutputIntents']
        self.assertEqual(1, len(output_intents))
        profile = output_intents[0].get_object()['/DestOutputProfile'].get_object()
        self.assertEqual(b'original icc profile', profile.get_data())


class TestFieldAccess(unittest.TestCase):
    """Test field getting and setting operations"""

    def setUp(self):
        self.test_files_dir = os.path.join(os.path.dirname(__file__), 'sample_invoices')
        self.test_file = os.path.join(self.test_files_dir, 'embedded_data.pdf')

    def test_get_field(self):
        """Test getting field values from embedded XML"""
        factx = FacturX(self.test_file)
        # These fields should exist in embedded_data.pdf
        invoice_type = factx['type']
        self.assertIsNotNone(invoice_type)
        currency = factx['currency']
        self.assertIsNotNone(currency)

    def test_set_field(self):
        """Test setting field values"""
        no_embed_file = os.path.join(self.test_files_dir, 'no_embedded_data.pdf')
        factx = FacturX(no_embed_file)

        # Set various fields
        factx['seller_name'] = 'Test Company'
        factx['buyer_name'] = 'Buyer Company'
        factx['invoice_number'] = 'INV-2025-001'

        # Verify fields were set
        self.assertEqual(factx['seller_name'], 'Test Company')
        self.assertEqual(factx['buyer_name'], 'Buyer Company')
        self.assertEqual(factx['invoice_number'], 'INV-2025-001')

    def test_set_date_field(self):
        """Test setting date fields with datetime objects"""
        no_embed_file = os.path.join(self.test_files_dir, 'no_embedded_data.pdf')
        factx = FacturX(no_embed_file)

        test_date = datetime(2025, 10, 2)
        factx['date'] = test_date

        # Verify date was set and can be retrieved
        retrieved_date = factx['date']
        self.assertEqual(retrieved_date, test_date)


class TestValidation(unittest.TestCase):
    """Test XML validation functionality"""

    def setUp(self):
        self.test_files_dir = os.path.join(os.path.dirname(__file__), 'sample_invoices')

    def test_validation_with_embedded_data(self):
        """Test that embedded data PDFs validate correctly"""
        test_file = os.path.join(self.test_files_dir, 'embedded_data.pdf')
        factx = FacturX(test_file)
        # Should validate successfully or return False if required fields are missing
        result = factx.is_valid()
        self.assertIsInstance(result, bool)

    def test_validation_with_required_fields(self):
        """Test validation checks for required fields"""
        no_embed_file = os.path.join(self.test_files_dir, 'no_embedded_data.pdf')
        factx = FacturX(no_embed_file)

        # Set some common fields
        factx['date'] = datetime.now()
        factx['seller_name'] = 'Seller Inc'
        factx['buyer_name'] = 'Buyer Inc'
        factx['seller_country'] = 'FR'

        # Validation will check for required fields and return True/False
        # The minimum level has several required fields
        is_valid = factx.is_valid()
        # Even if not valid, this should not raise an exception
        self.assertIsInstance(is_valid, bool)


class TestExport(unittest.TestCase):
    """Test export functionality (JSON, YAML)"""

    def setUp(self):
        self.test_files_dir = os.path.join(os.path.dirname(__file__), 'sample_invoices')
        self.compare_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.compare_dir, ignore_errors=True)

    def test_to_dict(self):
        """Test converting XML to dictionary"""
        test_file = os.path.join(self.test_files_dir, 'embedded_data.pdf')
        factx = FacturX(test_file)

        result_dict = factx.to_dict()
        self.assertIsInstance(result_dict, dict)
        self.assertIn('currency', result_dict)
        self.assertIn('type', result_dict)

    def test_write_json(self):
        """Test exporting to JSON file"""
        test_file = os.path.join(self.test_files_dir, 'embedded_data.pdf')
        factx = FacturX(test_file)

        json_path = os.path.join(self.compare_dir, 'test_output.json')

        # Set required fields for validation
        factx['seller_country'] = 'FR'
        factx['buyer_country'] = 'FR'

        if factx.is_valid():
            factx.write_json(json_path)
            self.assertTrue(os.path.isfile(json_path))
            os.remove(json_path)

    def test_write_yaml(self):
        """Test exporting to YAML file"""
        test_file = os.path.join(self.test_files_dir, 'embedded_data.pdf')
        factx = FacturX(test_file)

        yaml_path = os.path.join(self.compare_dir, 'test_output.yml')

        # Set required fields for validation
        factx['seller_country'] = 'FR'
        factx['buyer_country'] = 'FR'

        if factx.is_valid():
            factx.write_yaml(yaml_path)
            self.assertTrue(os.path.isfile(yaml_path))
            os.remove(yaml_path)


class TestDifferentLevels(unittest.TestCase):
    """Test different Factur-X conformance levels"""

    def setUp(self):
        self.test_files_dir = os.path.join(os.path.dirname(__file__), 'sample_invoices')

    def test_minimum_level(self):
        """Test loading PDF with MINIMUM level"""
        test_file = os.path.join(self.test_files_dir, 'Facture_FR_MINIMUM.pdf')
        if os.path.exists(test_file):
            factx = FacturX(test_file)
            self.assertEqual(factx.flavor.level, 'minimum')

    def test_basic_level(self):
        """Test loading PDF with BASIC level"""
        test_file = os.path.join(self.test_files_dir, 'Facture_FR_BASIC.pdf')
        if os.path.exists(test_file):
            factx = FacturX(test_file)
            self.assertEqual(factx.flavor.level, 'basic')

    def test_en16931_level(self):
        """Test loading PDF with EN16931 level"""
        test_file = os.path.join(self.test_files_dir, 'Facture_FR_EN16931.pdf')
        if os.path.exists(test_file):
            factx = FacturX(test_file)
            self.assertEqual(factx.flavor.level, 'en16931')


def main():
    unittest.main()


if __name__ == '__main__':
    main()
