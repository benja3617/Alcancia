"""Lista fija de categorías, guardada en categorias.json (Semana 10: JSON)."""

import json
from pathlib import Path

RUTA_CATEGORIAS = Path(__file__).parent / "categorias.json"


def cargar_categorias() -> list[dict]:
    """Lee categorias.json y retorna la lista de categorías."""
    with open(RUTA_CATEGORIAS, encoding="utf-8") as archivo:
        return json.load(archivo)


def ids_de_categorias() -> set[str]:
    """Los ids válidos, como conjunto: preguntar 'x in conjunto' es instantáneo (Semana 3)."""
    return {categoria["id"] for categoria in cargar_categorias()}


def icono_de(categoria_id: str) -> str:
    """El emoji de una categoría, o 📦 si no existe."""
    for categoria in cargar_categorias():
        if categoria["id"] == categoria_id:
            return categoria["icono"]
    return "📦"
