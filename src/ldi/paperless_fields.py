"""Geprüfte LDI-Werte als dynamisch angelegte Paperless-Zusatzfelder."""

from decimal import Decimal

from ldi.jobs import NeedsReview
from ldi.paperless_catalogue import resolve_catalogue
from ldi.taxonomy import Taxonomy

# ACL-Domain und interne Beleg-IDs verlassen LDI nicht.
FIELDS = {
    "classification_domain": ("Fachliche Domain", "longtext", "classification_domains"),
    "organisation": ("Eigene Organisation", "longtext", "organisations"),
    "project": ("Projekt / Produkt", "longtext", "projects"),
    "property": ("Immobilie", "longtext", "properties"),
    "subjects": ("Sachgebiete", "longtext", "subjects"),
    "sender_name": ("Absender laut Dokument", "longtext", None),
    "recipient_name": ("Empfänger laut Dokument", "longtext", None),
    "received_date": ("Eingangsdatum", "date", None),
    "due_date": ("Fälligkeitsdatum", "date", None),
    "language": ("Sprache", "string", None),
    "summary": ("Zusammenfassung", "longtext", None),
    "amount": ("Gesamtbetrag", "monetary", None),
    "net": ("Nettobetrag", "monetary", None),
    "tax": ("Steuerbetrag", "monetary", None),
    "additional_expenses": ("Zusätzliche Auslagen", "monetary", None),
    "currency": ("Währung", "string", None),
    "invoice_number": ("Rechnungsnummer", "longtext", None),
    "customer_number": ("Kundennummer", "longtext", None),
    "order_number": ("Bestellnummer", "longtext", None),
    "delivery_date": ("Lieferdatum", "date", None),
    "contract_reference": ("Vertragsreferenz", "longtext", None),
    "contract_start": ("Vertragsbeginn", "date", None),
    "contract_end": ("Vertragsende", "date", None),
    "notice_period": ("Kündigungsfrist", "longtext", None),
    "renewal_terms": ("Verlängerungsregel", "longtext", None),
    "payment_interval": ("Zahlungsintervall", "longtext", None),
    "contract_parties": ("Vertragsparteien", "longtext", None),
}


def custom_values(worker, job, fields):
    taxonomy = Taxonomy(worker.cfg.taxonomy)
    result = []
    for key, (label, data_type, category) in FIELDS.items():
        value = fields.get(key)
        if value is None or value == "" or value == [] or value == "UNASSIGNED":
            continue
        if category:
            identifiers = value if isinstance(value, list) else [value]
            try:
                value = "; ".join(taxonomy.data[category][i]["label"] for i in identifiers)
            except KeyError as exc:
                raise NeedsReview("unknown_catalogue_value") from exc
        elif data_type == "monetary":
            number = Decimal(str(value))
            if not number.is_finite() or number != number.quantize(Decimal("0.01")):
                raise NeedsReview("paperless_amount_precision")
            value = str(fields["currency"]) + format(number, ".2f")
        else:
            value = str(value)
        identifier = resolve_catalogue(
            worker, job, "custom_fields", key, label="LDI · " + label, data_type=data_type
        )
        result.append({"field": identifier, "value": value})
    return result
