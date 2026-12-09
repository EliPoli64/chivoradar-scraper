"""Helpers shared by the site parsers for turning markup into readable text."""

import re
from typing import Iterable, Optional

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

_ACCENTOS = str.maketrans(
    "áéíóúüñÁÉÍÓÚÜÑ",
    "aeiouunAEIOUUN",
)

# Tags that visually start a new line. They are the only ones that introduce
# line breaks, so inline markup (<strong>, <a>, <em>...) does not split words.
_BLOQUES = {
    "address", "article", "aside", "blockquote", "dd", "div", "dl", "dt",
    "figcaption", "figure", "footer", "h1", "h2", "h3", "h4", "h5", "h6",
    "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section",
    "table", "tbody", "td", "tfoot", "th", "thead", "tr", "ul",
}


def _recorrer(nodo: Tag) -> list[str]:
    partes: list[str] = []
    for hijo in nodo.children:
        if isinstance(hijo, Comment):
            continue
        if isinstance(hijo, NavigableString):
            partes.append(str(hijo))
            continue
        if not isinstance(hijo, Tag) or hijo.name in ("script", "style"):
            continue
        if hijo.name == "br":
            partes.append("\n")
            continue
        interno = _recorrer(hijo)
        if hijo.name in _BLOQUES:
            partes.append("\n")
            partes.extend(interno)
            partes.append("\n")
        else:
            partes.extend(interno)
    return partes


def htmlATexto(valor) -> str:
    """Convert a Tag or an HTML/markdown string into normalized plain text.

    Block elements and <br> become line breaks, inline tags are kept in place so
    words are not glued together, and blank lines / trailing spaces are removed.
    """
    if valor is None:
        return ""

    if isinstance(valor, Tag):
        texto = "".join(_recorrer(valor))
    else:
        texto = str(valor)
        if "<" in texto and ">" in texto:
            texto = "".join(_recorrer(BeautifulSoup(texto, "lxml")))
        else:
            texto = texto.replace("\r\n", "\n").replace("\r", "\n")

    lineas = [re.sub(r"[ \t\f\v]+", " ", linea).strip() for linea in texto.split("\n")]
    return "\n".join(linea for linea in lineas if linea)


def _clave(texto: str) -> str:
    """Lowercase + accent folding, so "SAN JOSE" matches "San José"."""
    return texto.lower().translate(_ACCENTOS)


def componerDireccion(partes: Iterable[Optional[str]]) -> Optional[str]:
    """Join address parts, skipping any that are already contained in another.

    Ticket sites often repeat the city/region/country inside `streetAddress`, so
    this keeps the most specific version of each part instead of duplicating it.
    """
    acumulado: list[str] = []
    for parte in partes:
        if not parte:
            continue
        limpio = " ".join(str(parte).split())
        if not limpio:
            continue
        clave = _clave(limpio)
        if any(clave in _clave(anterior) for anterior in acumulado):
            continue
        acumulado = [anterior for anterior in acumulado if _clave(anterior) not in clave]
        acumulado.append(limpio)
    return ", ".join(acumulado) or None


def direccionDesdeEvento(evento: dict) -> Optional[str]:
    """Build a full street address from a schema.org Event `location.address`."""
    ubicacion = evento.get("location") or {}
    direccion = ubicacion.get("address")

    if isinstance(direccion, str):
        return componerDireccion([direccion])
    if not isinstance(direccion, dict):
        return None

    paisOriginal = (direccion.get("addressCountry") or "").strip()
    pais = "Costa Rica" if paisOriginal.upper() == "CR" else paisOriginal

    calle = (direccion.get("streetAddress") or "").strip()
    for candidato in (pais, paisOriginal):
        if candidato and calle and _clave(calle).endswith(_clave(candidato)):
            # Keep the country at the end instead of in the middle of the address.
            calle = calle[: len(calle) - len(candidato)].rstrip(" ,")
            break

    resultado = componerDireccion([
        calle,
        direccion.get("addressLocality"),
        direccion.get("addressRegion"),
        direccion.get("postalCode"),
        pais,
    ])
    if resultado and pais and _clave(resultado) == _clave(pais):
        return None
    return resultado
