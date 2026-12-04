import re
from urllib.parse import urlsplit


def listing_id(url):
    match = re.fullmatch(r"/product/(?:[\w-]+-)?(\d+)/?(?:questions/?)?", urlsplit(url).path)
    return match[1] if match else None


def edition(text, name):
    text = re.sub(r"\bне\s+(?:китайск\w+|глобальн\w+)\s+верси\w+", "", text.casefold())
    if re.search(r"парти\w*.{0,30}меня|верси\w*.{0,25}зависит|перед заказом.{0,50}уточн|перепрош|переустанов", text):
        return "ambiguous"
    cn = re.search(r"китайск\w+\s+верси\w+|\b(?:cn|china)\b|chinese version", text)
    gl = re.search(r"глобальн\w+\s+верси\w+|международн\w+\s+верси\w+|"
                   r"\b(?:global|international|eac)\b|ростест|\beu\s+\d", text)
    other = re.search(r"рынка\s+сша|верси\w+\s+сша|американск\w+\s+верси\w+|"
                      r"индийск\w+\s+верси\w+|корейск\w+\s+верси\w+", text)
    if re.fullmatch(r"oneplus\s+15", name, re.I):
        cn = cn or "plk110" in text
        gl = gl or "cph2747" in text
        other = other or re.search(r"\bcph274[59]\b", text)
    if int(bool(cn)) + int(bool(gl)) + int(bool(other)) > 1:
        return "ambiguous"
    return "cn" if cn else "global" if gl else "other" if other else None


def confirmed_edition(title, name, seller_answers=()):
    declared = edition(title, name)
    if declared is not None:
        return declared
    labels = {label for text in seller_answers if (label := edition(text, name))}
    return next(iter(labels)) if len(labels) == 1 else None
