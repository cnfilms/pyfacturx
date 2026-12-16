# pyfacturx

Python library writing Factur-X / ZUGFeRD invoices: a PDF/A-3 with the structured invoice
(Cross Industry Invoice XML, EN 16931) embedded as `factur-x.xml`.

Factur-X 1.0 and ZUGFeRD >= 2.1 are technically identical (same CII XML, same XMP schema, same
attachment name): the library is used for French invoices sent to an approved platform and for
German ZUGFeRD invoices.

## Features

- **Typed model**: the invoice is a set of dataclasses (`CrossIndustryInvoice`, `TradeParty`,
  `LineItem`, `TradeTax`...), repeated blocks are lists. The EN 16931 business terms (BT-xx) are
  given next to each field.
- **Explicit XML writing**: every XML path is written by `CrossIndustryInvoiceBuilder`, in the
  order of the XSD. A missing value (`None` or `""`) is not written.
- **Two levels**: `basicwl` and `en16931_fe`. Data a level cannot carry (e.g. lines in BASIC WL)
  is not written, it does not raise.
- **XSD validation**: the errors are returned as a list, never raised.
- **PDF/A-3**: XML attachment, XMP metadata with the Factur-X extension schema, sRGB OutputIntent.
- **Python 3.9+**, dependencies: `lxml`, `pypdf`.

## Installation

```bash
uv add "pyfacturx @ git+https://github.com/cnfilms/pyfacturx.git@v4.0.0"
```

## Usage

```python
from datetime import date
from decimal import Decimal

from facturx import (
    CrossIndustryInvoice, DocumentTypeCode, FacturXFactory, Level, LineItem, MonetarySummation,
    PaymentMeans, PaymentMeansCode, PdfMetadata, PostalAddress, TradeParty, TradeTax,
)

invoice = CrossIndustryInvoice(
    number="2026-0001",
    type_code=DocumentTypeCode.INVOICE,
    issue_date=date(2026, 11, 25),
    currency="EUR",
    seller=TradeParty(
        name="Verleih GmbH",
        address=PostalAddress(country_code="DE", post_code="10115", line_one="Hauptstr. 1", city="Berlin"),
        vat_id="DE123456789",
    ),
    buyer=TradeParty(name="Kino GmbH", address=PostalAddress(country_code="DE", city="Muenchen")),
    taxes=[TradeTax(basis_amount=Decimal("100.00"), calculated_amount=Decimal("19.00"),
                    category_code="S", rate=Decimal("19.00"))],
    totals=MonetarySummation(line_total=Decimal("100.00"), tax_basis_total=Decimal("100.00"),
                             tax_total=Decimal("19.00"), grand_total=Decimal("119.00"),
                             due_payable=Decimal("119.00")),
    lines=[LineItem(line_id="1", name="Festpreis Film", net_price=Decimal("100.00"),
                    line_total=Decimal("100.00"), vat_category_code="S", vat_rate=Decimal("19.00"))],
    delivery_date=date(2026, 11, 25),
    payment_means=PaymentMeans(PaymentMeansCode.SEPA_CREDIT_TRANSFER, iban="DE89370400440532013000"),
)

factory = FacturXFactory(Level.EN16931_FE)
xml = factory.builder().build(invoice)            # lxml element
errors = factory.validator().errors(xml)          # [] when valid against the XSD
factory.pdf_writer().write("invoice.pdf", xml, "invoice.pdf", PdfMetadata.from_invoice(invoice))
```

The source PDF is read before the output is written: both can be the same path. Paths, bytes and
binary files are accepted.

### Reading the XML of a Factur-X PDF

```python
from facturx import extract_xml

xml = extract_xml("invoice.pdf")  # bytes of factur-x.xml, None when the PDF has none
```

## Levels

| Level | Guideline (BT-24) | Lines, ship to, BIC, billing period, payment terms text |
|---|---|---|
| `Level.BASICWL` | `urn:factur-x.eu:1p0:basicwl` | not written |
| `Level.EN16931_FE` | `urn:cen.eu:en16931:2017` | written |

`FacturXFactory` also accepts the level as a string (`"basicwl"`, `"en16931_fe"`).

## Testing

```bash
uv run --group dev pytest --cov=facturx --cov-report=term-missing
```

- `tests/snapshots/xml`: XML written for real-life French and German invoices
  (`tests/snapshots/scenarios.py`). A change of the XML shows up as a diff on these files.
- `tests/test_en16931_schematron.py`: the XSD only checks the structure; these tests also run the
  official EN 16931 CII schematron (XSLT 2.0 from
  [ConnectingEurope/eInvoicing-EN16931](https://github.com/ConnectingEurope/eInvoicing-EN16931),
  version in `tests/en16931/__init__.py`) through Saxon-HE (`saxonche`, `dev` dependency group,
  no Java needed). They are skipped when `saxonche` is not installed.

## Migrating from 3.x

Version 4 replaces the dict-style `FacturX` object (`fx["seller_name"] = ...`, XML templates,
`fields.yml`) by the model and the builder. In 3.x, assigning a repeated field again duplicated
the last XML block: values of a line, a note or a VAT breakdown leaked into the next one, or
were overwritten, depending on the assignment order.

| 3.x | 4.x |
|---|---|
| `FacturX(pdf, flavor="factur-x", level=...)` | `FacturXFactory(level)` |
| `fx["field"] = value` | fields of `CrossIndustryInvoice` |
| `fx["seller_email"] = "0225:123"` | `ElectronicAddress("0225", "123")` |
| `fx.write_pdf(path)` | `factory.pdf_writer().write(pdf, xml, path, metadata)` |
| `fx.xml_str` | `serialize(xml)` |
| `FacturX(pdf).xml_str` (reading) | `extract_xml(pdf)` |
| `fx.flavor.check_xsd(...)` | `factory.validator().errors(xml)` |
| levels `minimum`, `basic`, `en16931` | removed |
| `is_valid`, `to_dict`, `write_json`, `write_yaml` | removed |

## Project History

This project is a continuation of previous Factur-X libraries:

1. Originally forked from [Akretion's factur-x](https://github.com/akretion/factur-x)
2. Then forked from [invoice-x's factur-x-ng](https://github.com/invoice-x/factur-x-ng)
3. Then forked from [cnfilms' factur-x-ng](https://github.com/cnfilms/factur-x-ng)

## License

BSD License (same as upstream projects)

## Resources

- [Factur-X Official Documentation (FNFE)](https://fnfe-mpe.org/factur-x/)
- [EN 16931 European Standard](https://ec.europa.eu/digital-building-blocks/wikis/display/DIGITAL/Obtaining+a+copy+of+the+European+standard+on+eInvoicing)
