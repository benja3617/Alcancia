"""A dónde se va tu plata cada mes: gastos fijos y deudas, en un solo lugar.

Solo muestra (no se edita nada aquí): para cambiar algo están las otras pestañas.
"""

from math import ceil

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from frontend import api
from frontend.comun import FRECUENCIA_GASTO, SERIES, dinero, espacio_actual, estilo, fecha_corta, grafico

FIJO, DEUDA = "🧾 Gasto fijo", "📅 Deuda"
COLOR = {FIJO: SERIES[0], DEUDA: SERIES[1]}  # el color sigue al tipo, nunca al tamaño


def cuota_al_mes(objetivo: dict) -> int:
    """Una cuota semanal pesa 52/12 veces al mes."""
    if objetivo["frecuencia_cuota"] == "semanal":
        return ceil(objetivo["monto_cuota"] * 52 / 12)
    return objetivo["monto_cuota"]


def mostrar() -> None:
    espacio = espacio_actual()
    try:
        fijos = api.get("/api/gastos-fijos")
        objetivos = api.get(f"/api/espacios/{espacio['id']}/objetivos", estado="activo")
        cuadre = api.get(f"/api/espacios/{espacio['id']}/cuadre")
    except api.ErrorAPI as e:
        st.error(e.mensaje)
        return

    # ---------------- Una fila por cosa que se lleva plata cada mes ----------------
    proximo = {}
    for v in fijos["calendario"]:  # ya viene por fecha: el primero sin pagar de cada gasto
        if v["pagado"] is None:
            proximo.setdefault(v["gasto_id"], v["fecha"])
    filas = [{
        "Qué": g["nombre"], "Tipo": FIJO, "al_mes": g["mensual"],
        "Detalle": (f"{FRECUENCIA_GASTO[g['frecuencia']]} · {dinero(g['monto'])}" if g["frecuencia"] != "mensual"
                    else "Mensual"),
        "Próximo pago": fecha_corta(proximo.get(g["id"])),
    } for g in fijos["gastos"]]
    deudas = [o for o in objetivos if o["tipo"] == "pago" and o["falta"] > 0]
    filas += [{
        "Qué": f"{o['icono'] or '📅'} {o['nombre']}", "Tipo": DEUDA, "al_mes": cuota_al_mes(o),
        "Detalle": (f"{o['cuotas_pagadas']}/{o['cantidad_cuotas']} cuotas · faltan {dinero(o['falta'])} · "
                    f"termina {fecha_corta(o['fecha_limite'])}"),
        "Próximo pago": fecha_corta(o["proxima_cuota"]["fecha"]) if o["proxima_cuota"] else "—",
    } for o in deudas]

    if not filas:
        st.info("Aquí vas a ver a dónde se va tu plata cada mes. Agrega tus **gastos fijos** (arriendo, "
                "luz, isapre…) y tus **deudas en cuotas** en las otras pestañas.", icon="💸")
        return

    df = pd.DataFrame(filas)
    total_fijos = int(df.loc[df["Tipo"] == FIJO, "al_mes"].sum())
    total_deudas = int(df.loc[df["Tipo"] == DEUDA, "al_mes"].sum())
    entra = cuadre["capacidad"]["ingreso_esperado"]

    # ---------------- Las cifras ----------------
    c1, c2 = st.columns(2)
    c3, c4 = st.columns(2)
    c1.metric("💵 Te entra al mes", dinero(entra), border=True,
              help="Tu sueldo, o el promedio de lo que registras con «Me entró plata».")
    c2.metric("🧾 Gastos fijos", dinero(total_fijos), border=True,
              help="Al mes, con lo que no es mensual repartido (lo anual dividido en 12).")
    c3.metric("📅 Cuotas de deudas", dinero(total_deudas), border=True,
              help=f"Lo que pagas al mes en cuotas. En total debes {dinero(sum(o['falta'] for o in deudas))}.")
    if entra:
        se_va = total_fijos + total_deudas
        c4.metric("📊 Se te va", f"{round(se_va * 100 / entra)}%", border=True,
                  help="Gastos fijos + cuotas, sobre lo que te entra.")
        en_100 = lambda x: round(x * 100 / entra)  # noqa: E731
        queda = entra - se_va
        st.markdown(f"De cada **$100** que te entran, **${en_100(total_fijos)}** se van en gastos fijos y "
                    f"**${en_100(total_deudas)}** en deudas. "
                    + (f"Te quedan **{dinero(queda)}** al mes para ahorrar y el día a día."
                       if queda >= 0 else f"⚠️ Te faltan **{dinero(-queda)}** al mes para cubrirlo todo."))
    else:
        c4.metric("📊 Se te va", "—", border=True)
        st.caption("Pon tu sueldo en Cuenta (o registra lo que te entra) para ver qué parte de tu plata se lleva cada cosa.")

    # ---------------- El gráfico: de la que más pesa a la que menos ----------------
    orden = df.sort_values("al_mes")  # en barras horizontales, la última queda arriba
    fig = go.Figure()
    for tipo in (FIJO, DEUDA):
        parte = orden[orden["Tipo"] == tipo]
        if parte.empty:
            continue
        fig.add_bar(
            y=parte["Qué"], x=parte["al_mes"], orientation="h", name=tipo,
            marker=dict(color=COLOR[tipo], cornerradius=4), customdata=parte[["Detalle"]],
            hovertemplate="<b>%{y}</b><br>$%{x:,.0f} al mes<br>%{customdata[0]}<extra></extra>",
        )
    estilo(fig, alto=max(220, 44 * len(df) + 90))
    fig.update_layout(barmode="stack", yaxis=dict(categoryorder="array", categoryarray=list(orden["Qué"])),
                      legend=dict(traceorder="normal"))
    # En horizontal, los montos van en el eje x y los nombres en el y
    fig.update_xaxes(tickprefix="$", tickformat=",.0f", showgrid=True, gridcolor="#e7e7e7")
    fig.update_yaxes(tickprefix="", showgrid=False)
    grafico(fig)

    # ---------------- La tabla (lo mismo, en números) ----------------
    tabla = df.sort_values("al_mes", ascending=False).copy()
    tabla["Al mes"] = tabla["al_mes"].map(dinero)
    st.dataframe(tabla[["Qué", "Tipo", "Al mes", "Próximo pago", "Detalle"]], hide_index=True, width="stretch")
