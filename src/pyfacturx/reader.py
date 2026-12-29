"""Reads the Factur-X XML embedded in a PDF."""

import os
from io import BytesIO
from typing import Optional

from pypdf import PdfReader

from pyfacturx.constants import FACTURX_FILENAME, PdfSource


def open_pdf(pdf: PdfSource) -> BytesIO:
    """In-memory copy of the PDF: the source file can then be overwritten."""
    if isinstance(pdf, bytes):
        return BytesIO(pdf)
    if isinstance(pdf, (str, os.PathLike)):
        with open(pdf, "rb") as f:
            return BytesIO(f.read())
    pdf.seek(0)
    return BytesIO(pdf.read())


def extract_xml(pdf: PdfSource) -> Optional[bytes]:
    """The embedded ``factur-x.xml``, or None when the PDF has none."""
    attachments = PdfReader(open_pdf(pdf)).attachments
    if FACTURX_FILENAME not in attachments:
        return None
    xml: bytes = attachments[FACTURX_FILENAME][0]
    return xml
