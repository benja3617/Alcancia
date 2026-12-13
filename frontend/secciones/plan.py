"""El detalle del plan período a período, que se muestra en Inicio."""

import pandas as pd
import streamlit as st

from frontend.comun import FRECUENCIA, dinero, fecha_corta


# ---------------- Mes a mes ----------------
def mes_a_mes(espacio: dict, plan: dict, objetivos: list[dict]) -> None:
    """La tabla período por período (lo que antes era el gráfico de barras)."""
    unidad = FRECUENCIA[plan["frecuencia"]]
    con_plazo = {o["id"] for o in objetivos if o["tipo"] == "pago" or o["fecha_limite"] or o["aporte_periodo"]}
    filas = []
    for p in plan["periodos"]:
        fila = {"Desde": fecha_corta(p["inicio"])}
        for a in p["asignaciones"]:
            atrasado = a["asignado"] < a["pedido"] and a["id"] in con_plazo
            fila[a["nombre"]] = dinero(a["asignado"]) + (" ⚠️" if atrasado else "")
        fila["Total"] = dinero(p["total_asignado"])
        fila["Sobra"] = dinero(p["sobrante"]) if p["sobrante"] is not None else "—"
        filas.append(fila)
    st.dataframe(pd.DataFrame(filas).fillna("—"), hide_index=True)
    st.caption(f"⚠️ = recibió menos de lo que necesitaba para ir al día. El primer {unidad} "
               f"cuenta desde el {'día 1' if plan['frecuencia'] == 'mensual' else 'lunes'} "
               "e incluye lo que ya aportaste.")


# ---------------- Simulador ----------------
