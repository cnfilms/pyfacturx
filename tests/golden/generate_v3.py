"""
Freeze the XML written by pyfacturx 3.x for the way distri-api and allemagne use it.

The v4 refactor (model + builder) must produce the same XML for the same invoices, except for
the v3 bugs it fixes on repeated blocks (0..n): those differences are applied to the frozen files
in a dedicated, reviewed change.

The call sequences below replay ``FactToFacturXService`` / ``AvoirToFacturXService``
(distri-api, cinego/service/factures/internal/facturx/facture_x_service.py) and
``EinvoicingService.build_facturx`` (allemagne, cinego/service/einvoicing/einvoicing_service.py).

Only runs against the v3 API. Regenerate with:
    uv run python -m tests.golden.generate_v3
Deleted once the v4 builder is in place.
"""

import datetime
import os
from decimal import Decimal
from io import BytesIO

from pypdf import PdfWriter

from facturx import FacturX

HERE = os.path.dirname(os.path.abspath(__file__))
BASICWL = "basicwl"
EN16931_FE = "en16931_fe"
CENT = Decimal("0.01")


def _blank_pdf():
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    pdf = BytesIO()
    writer.write(pdf)
    pdf.seek(0)
    return pdf


def _dt(year, month, day):
    return datetime.datetime(year, month, day)


# ------------------------------------------------------------------------------------------------
# distri-api
# ------------------------------------------------------------------------------------------------
DISTRI_SIRET = "12345678900011"
CINEMA_SIRET = "98765432100022"


def _distri_seller(fx, level):
    fx["seller_name"] = "DISTRI TEST"
    fx["seller_global_siret"] = DISTRI_SIRET
    fx["seller_tva_intra"] = "FR12123456789"
    fx["seller_iban"] = "FR7600000000000000000000000"
    fx["seller_bic"] = "TESTFRPP"
    fx["seller_payment_type_code"] = 58
    fx["seller_email"] = "0225:123456789"
    fx["seller_country"] = "FR"
    fx["seller_post_code"] = "75003"
    fx["seller_address"] = "1 RUE DES ARCHIVES"
    fx["seller_city_name"] = "PARIS"
    fx["seller_account_name"] = "BANQUE TEST"
    for code, content in [
        ("PMD", "Tout retard de paiement donnera lieu a une penalite egale a 3 fois le taux legal"),
        ("PMT", "Indemnite forfaitaire de 40 euros pour frais de recouvrement"),
        ("AAB", "Montant net d'escompte. TVA acquittee sur les debits."),
    ]:
        fx["included_note_content"] = content
        fx["included_note_subject_code"] = code
    fx["seller_specified_siret"] = DISTRI_SIRET[:9] if level == EN16931_FE else DISTRI_SIRET


def _distri_buyer(fx, level):
    fx["buyer_bon_commande"] = "547/070"
    fx["buyer_siret"] = CINEMA_SIRET
    fx["buyer_specified_siret"] = fx["buyer_siret"][:9] if level == EN16931_FE else fx["buyer_siret"]
    fx["buyer_engagement_number"] = "547/070"
    fx["buyer_code_service"] = "04373 DGATL-DC-PAICT"
    fx["buyer_name"] = "CINEMA TEST SARL"
    fx["buyer_address"] = "2 PLACE DU CINEMA"
    fx["buyer_address_2"] = ""
    fx["buyer_post_code"] = "69001"
    fx["buyer_city_name"] = "LYON"
    fx["buyer_country"] = "FR"
    fx["buyer_tva_intra"] = "FR98987654321"
    fx["buyer_email"] = "0225:987654321"
    fx["shipping_country"] = "FR"
    fx["shipping_identifier"] = "123456"
    fx["shipping_address"] = "LE CINEMA"
    fx["shipping_city"] = "LYON"


# (montant_reel, coef_mult, num_bordereau, taux_reel, type_data)
DISTRI_LINES = [
    (Decimal("50.00"), Decimal("1.1"), "", 50.0, "MG"),
    (Decimal("8.81"), Decimal("1.1"), "06993", 50.0, "BORD"),
    (Decimal("25.00"), Decimal("1.2"), "06994", 0.0, "PORT_AV"),
]


def _distri_document(level, type_code):
    fx = FacturX(_blank_pdf(), flavor="factur-x", level=level)
    _distri_seller(fx, level)
    _distri_buyer(fx, level)
    date = _dt(2026, 9, 30)

    if type_code == 380:
        fx["included_note_content"] = "DISTRI TEST SAS - RCS PARIS - APE : 5913A - SIRET : " + DISTRI_SIRET
        fx["included_note_subject_code"] = "ABL"
        fx["invoice_number"] = "260900001"
        fx["date"] = date
        fx["date_delivery"] = date
        fx["type"] = type_code
        fx["date_due"] = _dt(2026, 10, 30)
    else:
        fx["avoir_number"] = "A260900001"
        fx["avoir_invoice_number"] = "260900001"
        fx["avoir_invoice_date"] = date
        fx["date"] = _dt(2026, 10, 15)
        fx["date_delivery"] = date
        fx["date_due"] = _dt(2026, 10, 15)
        fx["type"] = type_code
    fx["billing_date_start"] = date
    fx["billing_date_end"] = date

    tva_data = {}
    for amount, coef, _, _, _ in DISTRI_LINES:
        basis, tax = tva_data.get(coef, (Decimal("0"), Decimal("0")))
        tva_data[coef] = (basis + amount, tax + (amount * coef - amount).quantize(CENT))
    total_ht = sum(basis for basis, _ in tva_data.values())
    total_tax = sum(tax for _, tax in tva_data.values())
    fx["amount_basis"] = total_ht
    fx["amount_untaxed"] = total_ht
    fx["amount_tax"] = total_tax
    fx["amount_total"] = total_ht + total_tax
    fx["amount_to_pay"] = total_ht + total_tax

    for coef, (basis, tax) in tva_data.items():
        rate_as_str = str(float((coef - 1) * 100))
        fx["tva_type"] = "VAT"
        fx["tva_calculated"] = tax
        fx["tva_basis_amount"] = basis
        fx["tva_category_code"] = "O" if rate_as_str == "0" else "S"
        fx["tva_rate_header"] = rate_as_str

    for index, (amount, coef, num_bordereau, taux, type_data) in enumerate(DISTRI_LINES):
        fx["supply_chain_trade_line_item"] = ""
        fx["line_id"] = index + 1
        fx["charge_amount"] = amount
        fx["tva_rate_applicable_trade_tax"] = Decimal((coef - 1) * 100).quantize(CENT)
        fx["line_total_amount"] = amount
        fx["buyer_assigned_item_identifier"] = num_bordereau
        fx["item_name"] = "TAUX_LOCATION"
        fx["item_value"] = taux
        fx["seller_assigned_item_identifier"] = "160000"
        fx["item_name_identifier"] = "FILM TEST"
        if type_data == "MG":
            fx["item_description"] = "MG"
        if type_data == "PORT_AV":
            fx["item_description"] = "Frais de port"
    return fx


# ------------------------------------------------------------------------------------------------
# allemagne
# ------------------------------------------------------------------------------------------------
def _set_field(fx, name, value):
    if value is not None and value != "":
        fx[name] = value


# (amount_ht, vat_rate, label, identifier)
ALLEMAGNE_LINES = [
    (Decimal("1000.00"), Decimal("19.00"), "Festpreis Film A", "4711-01"),
    (Decimal("0.05"), Decimal("19.00"), "Werbung", None),
    (Decimal("100.00"), Decimal("7.00"), "Festpreis Film B", "4711-02"),
]


def _allemagne_document(type_code, iban=True, preceding=None):
    fx = FacturX(_blank_pdf(), flavor="factur-x", level=EN16931_FE)
    _set_field(fx, "invoice_number", "2026-0001")
    fx["type"] = type_code
    fx["currency"] = "EUR"
    _set_field(fx, "date", _dt(2026, 11, 25))
    _set_field(fx, "date_due", _dt(2026, 12, 9))
    _set_field(fx, "payment_description", "#SKONTO#TAGE=14#PROZENT=3.00#\n")
    _set_field(fx, "date_delivery", _dt(2026, 11, 25))
    _set_field(fx, "billing_date_start", _dt(2026, 11, 19))
    _set_field(fx, "billing_date_end", _dt(2026, 11, 25))
    if preceding:
        fx["avoir_invoice_number"] = preceding
        _set_field(fx, "avoir_invoice_date", _dt(2026, 11, 20))

    fx["seller_name"] = "Verleih GmbH"
    fx["seller_tva_intra"] = "DE123456789"
    fx["seller_address"] = "Hauptstr. 1"
    fx["seller_post_code"] = "10115"
    fx["seller_city_name"] = "Berlin"
    fx["seller_country"] = "DE"
    if iban:
        fx["seller_payment_type_code"] = 58
        fx["seller_iban"] = "DE89370400440532013000"
        fx["seller_bic"] = "COBADEFFXXX"

    fx["buyer_name"] = "Kino GmbH"
    fx["buyer_address"] = "Kinoweg 2"
    fx["buyer_address_2"] = ""
    fx["buyer_post_code"] = "80331"
    fx["buyer_city_name"] = "Muenchen"
    fx["buyer_country"] = "DE"
    fx["buyer_tva_intra"] = "DE987654321"

    breakdown = {}
    for amount, rate, _, _ in ALLEMAGNE_LINES:
        breakdown[rate] = breakdown.get(rate, Decimal("0")) + amount
    taxes = {rate: (basis, (basis * rate / 100).quantize(CENT)) for rate, basis in breakdown.items()}
    total_ht = sum(basis for basis, _ in taxes.values())
    total_tax = sum(tax for _, tax in taxes.values())
    fx["amount_basis"] = total_ht
    fx["amount_untaxed"] = total_ht
    fx["amount_tax"] = total_tax
    fx["amount_total"] = total_ht + total_tax
    fx["amount_to_pay"] = total_ht + total_tax

    for rate, (basis, tax) in taxes.items():
        fx["tva_type"] = "VAT"
        fx["tva_calculated"] = tax
        fx["tva_basis_amount"] = basis
        fx["tva_category_code"] = "O" if rate == 0 else "S"
        fx["tva_rate_header"] = rate

    for index, (amount, rate, label, identifier) in enumerate(ALLEMAGNE_LINES, start=1):
        fx["supply_chain_trade_line_item"] = ""
        fx["line_id"] = index
        fx["charge_amount"] = amount
        fx["line_total_amount"] = amount
        fx["tva_rate_applicable_trade_tax"] = rate
        fx["item_name_identifier"] = label
        if identifier:
            fx["seller_assigned_item_identifier"] = identifier
    return fx


SCENARIOS = {
    "distri_invoice_basicwl": lambda: _distri_document(BASICWL, 380),
    "distri_credit_note_basicwl": lambda: _distri_document(BASICWL, 381),
    "distri_invoice_en16931_fe": lambda: _distri_document(EN16931_FE, 380),
    "distri_credit_note_en16931_fe": lambda: _distri_document(EN16931_FE, 381),
    "allemagne_invoice": lambda: _allemagne_document(380),
    "allemagne_credit_note_without_iban": lambda: _allemagne_document(381, iban=False, preceding="2026-0042"),
    "allemagne_corrected_invoice": lambda: _allemagne_document(384, preceding="2026-0042"),
}


def main():
    for name, build in SCENARIOS.items():
        path = os.path.join(HERE, "v3", name + ".xml")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(build().xml_str)
        print(path)


if __name__ == "__main__":
    main()
