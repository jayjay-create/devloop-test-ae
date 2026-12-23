"""How IBANs are compared."""


def normalise_iban(text: str) -> str:
    return "".join(text.split()).upper()
