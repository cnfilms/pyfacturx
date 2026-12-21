"""
Factur-X levels supported by the library and what each one carries.

The builder is the same for every level: a level only switches blocks on or off, according to
its XSD. Data a level cannot carry (e.g. lines in BASIC WL) is not written.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Dict


@dataclass(frozen=True)
class LevelProfile:
    guideline_id: str  # BT-24
    xsd_filename: str
    xmp_conformance_level: str  # fx:ConformanceLevel of the PDF/A-3 XMP metadata
    has_lines: bool
    has_ship_to: bool
    has_payment_account_name: bool
    has_payment_bic: bool
    has_billing_period: bool
    has_payment_terms_description: bool


class Level(str, Enum):
    BASICWL = "basicwl"
    EN16931_FE = "en16931_fe"

    @property
    def profile(self) -> LevelProfile:
        return _PROFILES[self]


_PROFILES: Dict[Level, LevelProfile] = {
    Level.BASICWL: LevelProfile(
        guideline_id="urn:factur-x.eu:1p0:basicwl",
        xsd_filename="FACTUR-X_BASIC-WL.xsd",
        xmp_conformance_level="BASIC WL",
        has_lines=False,
        has_ship_to=False,
        has_payment_account_name=False,
        has_payment_bic=False,
        has_billing_period=False,
        has_payment_terms_description=False,
    ),
    Level.EN16931_FE: LevelProfile(
        guideline_id="urn:cen.eu:en16931:2017",
        xsd_filename="FACTUR-X_EN16931-FE.xsd",
        xmp_conformance_level="EN 16931",
        has_lines=True,
        has_ship_to=True,
        has_payment_account_name=True,
        has_payment_bic=True,
        has_billing_period=True,
        has_payment_terms_description=True,
    ),
}
