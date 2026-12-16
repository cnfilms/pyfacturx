"""XML namespaces of the Cross Industry Invoice (UN/CEFACT D16B)."""

from typing import Dict

RSM = "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
RAM = "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
QDT = "urn:un:unece:uncefact:data:standard:QualifiedDataType:100"
UDT = "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100"
XSI = "http://www.w3.org/2001/XMLSchema-instance"

NSMAP: Dict[str, str] = {"rsm": RSM, "ram": RAM, "qdt": QDT, "udt": UDT, "xsi": XSI}
