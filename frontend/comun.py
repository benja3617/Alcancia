"""Cosas que usan todas las páginas: formato de dinero, avisos, colores y gráficos."""

from datetime import date, timedelta

import plotly.graph_objects as go
import streamlit as st

# ---------- Colores (paleta validada para daltonismo; el orden importa) ----------
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
GRIS = "#9c9c9c"
TINTA = "#191919"
TINTA_2 = "#666666"
BIEN = "#0aac23"
MAL = "#dc3c3d"

FRECUENCIA = {"semanal": "semana", "mensual": "mes"}
TIPO_MOVIMIENTO = {"aporte": "➕ Aporte", "retiro": "➖ Retiro", "correccion": "✏️ Corrección"}
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def dinero(monto: int | None) -> str:
    """12345678 → "$12.345.678" (formato chileno: punto para los miles)."""
    if monto is None:
        return "—"
    signo = "-" if monto < 0 else ""
    return f"{signo}${abs(monto):,}".replace(",", ".")


def fecha_corta(texto: str | None) -> str:
    """"2027-03-01" → "1 mar 2027"."""
    if not texto:
        return "—"
    f = date.fromisoformat(texto[:10])
    return f"{f.day} {MESES[f.month - 1]} {f.year}"


def rango_periodo(periodo: dict) -> str:
    """"Del 1 dic 2026 al 31 dic 2026": el fin del plan es el día en que empieza
    el siguiente período, así que se muestra el día anterior."""
    ultimo = date.fromisoformat(periodo["fin"]) - timedelta(days=1)
    return f"Del {fecha_corta(periodo['inicio'])} al {fecha_corta(ultimo.isoformat())}"


def cuotas_desde_precio(precio: int, *, cantidad: int | None = None,
                        cuota: int | None = None) -> tuple[int, int]:
    """Arma (monto_cuota, cantidad) a partir del precio total.

    - Con la cantidad: cuota = precio / cantidad, redondeado hacia arriba.
    - Con la cuota: cantidad = cuántas cuotas hacen falta para cubrir el precio.
      Después se reparte el precio en esa cantidad, para que la última cuota no
      cobre de más (100.000 en cuotas de 30.000 → 4 cuotas de 25.000).
    Las cuotas son todas iguales, así que el total puede pasarse del precio por
    unos pocos pesos (menos que la cantidad de cuotas).
    """
    if cantidad is None:
        cantidad = -(-precio // cuota)       # división hacia arriba, sin importar math
    return -(-precio // cantidad), cantidad


def avisar(mensaje: str) -> None:
    """Guarda un mensaje para mostrarlo DESPUÉS del st.rerun() (si no, se perdería)."""
    st.session_state["aviso"] = mensaje


def mostrar_aviso_pendiente() -> None:
    if mensaje := st.session_state.pop("aviso", None):
        st.toast(mensaje, icon="✅")


def espacio_actual() -> dict:
    """Tu espacio personal, donde viven tus propósitos (lo deja listo app.py)."""
    return st.session_state["espacio"]


def colores_por_id(ids: list[int]) -> dict[int, str]:
    """Cada propósito conserva SU color aunque cambie el orden o se filtre.

    El color se asigna por id (orden de creación), no por posición en el gráfico.
    Pasados 8, el resto va en gris: con más colores ya no se distinguen.
    """
    return {id_: SERIES[i] if i < len(SERIES) else GRIS for i, id_ in enumerate(sorted(ids))}


def estilo(fig: go.Figure, alto: int = 340, leyenda: bool = True) -> go.Figure:
    """Aspecto común de todos los gráficos: fondo blanco, grilla suave, sin adornos."""
    fig.update_layout(
        height=alto,
        margin=dict(l=70, r=16, t=40, b=40),
        paper_bgcolor="#ffffff",
        plot_bgcolor="#ffffff",
        font=dict(color=TINTA_2, size=13),
        showlegend=leyenda,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title=None),
        hoverlabel=dict(bgcolor="#ffffff", font_color=TINTA, bordercolor="#e7e7e7"),
        bargap=0.25,
        separators=",.",  # coma decimal, punto para los miles
    )
    fig.update_xaxes(showgrid=False, linecolor="#c2c2c2", ticks="", title=None, automargin=True)
    fig.update_yaxes(gridcolor="#e7e7e7", zeroline=False, linecolor="#c2c2c2", title=None, automargin=True,
                     tickprefix="$", separatethousands=True)
    return fig


def grafico(fig: go.Figure) -> None:
    st.plotly_chart(fig, theme=None, config={"displayModeBar": False, "locale": "es"})


def error(e) -> None:
    st.error(e.mensaje, icon="⚠️")


# Plata extra: de dónde vino (las mismas claves que acepta el servidor)
ORIGENES = {"regalo": "🎁 Regalo", "bono": "💼 Bono", "aguinaldo": "🎄 Aguinaldo",
            "venta": "🛍️ Venta o pega", "otro": "✨ Otro"}
# "Me entró plata": lo mismo, más el pago normal de un trabajo o una boleta
ORIGENES_INGRESO = {"pago": "🧾 Pago o boleta", **ORIGENES}

FRECUENCIA_GASTO = {"mensual": "Mensual", "bimestral": "Cada 2 meses", "trimestral": "Cada 3 meses",
                    "semestral": "Cada 6 meses", "anual": "Una vez al año"}
MESES_LARGOS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                "septiembre", "octubre", "noviembre", "diciembre"]
