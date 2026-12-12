"""Estadísticas con pandas y Plotly: cómo has ido ahorrando en el tiempo."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from frontend import api
from frontend.comun import MESES, SERIES, TIPO_MOVIMIENTO, colores_por_id, dinero, espacio_actual, estilo, grafico

espacio = espacio_actual()
st.title("📊 Estadísticas")

try:
    movimientos = api.get(f"/api/espacios/{espacio['id']}/movimientos")
    objetivos = api.get(f"/api/espacios/{espacio['id']}/objetivos", estado="todos")
except api.ErrorAPI as e:
    st.error(e.mensaje)
    st.stop()

if not movimientos:
    st.info("Aún no hay movimientos. Cuando registres aportes, aquí verás cómo avanzas.", icon="📊")
    st.stop()

# ---------------- De JSON a DataFrame ----------------
# Cada movimiento es un dict; una lista de dicts se convierte directo en tabla.
df = pd.DataFrame(movimientos)
df["fecha"] = pd.to_datetime(df["fecha"])
df["mes"] = df["fecha"].dt.to_period("M").dt.to_timestamp()  # 2027-02-14 → 2027-02-01

c1, c2 = st.columns([2, 1])
nombres = sorted(df["objetivo"].unique())
filtro = c1.multiselect("Propósitos", nombres, placeholder="Todos")
if filtro:
    df = df[df["objetivo"].isin(filtro)]
agrupar = c2.segmented_control("Agrupar por", ["mes", "semana"], default="mes", required=True)
if agrupar == "semana":
    df["mes"] = df["fecha"].dt.to_period("W-SUN").dt.start_time

# ---------------- Cifras ----------------
aportes = df.loc[df["tipo"] == "aporte", "monto"].sum()
retiros = df.loc[df["tipo"] == "retiro", "monto"].sum()
por_periodo = df.groupby("mes")["efecto"].sum()
k1, k2, k3, k4 = st.columns(4)
k1.metric("Saldo total", dinero(int(df["efecto"].sum())), border=True)
k2.metric("Total aportado", dinero(int(aportes)), border=True)
k3.metric("Total retirado", dinero(int(retiros)), border=True)
k4.metric(f"Promedio por {agrupar}", dinero(int(por_periodo.mean())), border=True,
          help=f"Lo que cambió el saldo, en promedio, en cada {agrupar} con movimientos.")

# ---------------- Saldo en el tiempo (una sola serie: no necesita leyenda) ----------------
st.subheader("Cómo crece tu saldo")
diario = df.groupby("fecha")["efecto"].sum().cumsum()  # saldo acumulado al final de cada día
fig = go.Figure(go.Scatter(
    x=diario.index, y=diario.values, mode="lines+markers", line=dict(color=SERIES[0], width=2, shape="hv"),
    marker=dict(size=8, line=dict(color="#ffffff", width=2)),
    fill="tozeroy", fillcolor="rgba(37,125,224,0.10)",
    hovertemplate="%{x|%d-%m-%Y}<br>Saldo: $%{y:,.0f}<extra></extra>",
))
estilo(fig, alto=320, leyenda=False)
fig.update_xaxes(tickformat="%d-%m-%Y")  # números: así no salen los meses en inglés
grafico(fig)

izq, der = st.columns(2, gap="large")

# ---------------- Neto por período ----------------
with izq:
    st.subheader(f"Neto por {agrupar}")
    st.caption("Aportes menos retiros, más correcciones.")
    neto = por_periodo.reset_index()
    # Etiquetas en español hechas a mano ("feb 2027"): Plotly las pondría en inglés
    if agrupar == "mes":
        etiquetas = [f"{MESES[f.month - 1]} {f.year}" for f in neto["mes"]]
    else:
        etiquetas = [f"{f.day} {MESES[f.month - 1]}" for f in neto["mes"]]
    fig = go.Figure(go.Bar(
        x=etiquetas, y=neto["efecto"], marker_color=SERIES[0], marker_cornerradius=4,
        hovertemplate="%{x}<br>$%{y:,.0f}<extra></extra>",
    ))
    grafico(estilo(fig, alto=300, leyenda=False))

# ---------------- Por propósito ----------------
with der:
    st.subheader("Saldo por propósito")
    ids = {o["nombre"]: o["id"] for o in objetivos}
    colores = colores_por_id(list(ids.values()))
    por_objetivo = df.groupby("objetivo")["efecto"].sum().sort_values()
    fig = go.Figure(go.Bar(
        x=por_objetivo.values, y=por_objetivo.index, orientation="h", marker_cornerradius=4,
        marker_color=[colores.get(ids.get(n), SERIES[0]) for n in por_objetivo.index],
        text=[dinero(int(v)) for v in por_objetivo.values], textposition="outside", cliponaxis=False,
        hovertemplate="%{y}: $%{x:,.0f}<extra></extra>",
    ))
    estilo(fig, alto=300, leyenda=False)
    fig.update_layout(margin=dict(r=90))  # espacio para el monto a la derecha de cada barra
    fig.update_xaxes(showticklabels=False, showgrid=False)
    fig.update_yaxes(tickprefix="", gridcolor="rgba(0,0,0,0)")
    grafico(fig)

# ---------------- Por persona (solo compartidos) ----------------
if espacio["tipo"] == "compartido":
    st.subheader("¿Quién aportó cuánto?")
    por_persona = (df[df["tipo"] == "aporte"].groupby("usuario")["monto"].sum()
                   .sort_values(ascending=False))
    total = por_persona.sum()
    tabla = pd.DataFrame({
        "Persona": por_persona.index,
        "Aportado": [dinero(int(v)) for v in por_persona.values],
        "Porcentaje": [v / total for v in por_persona.values],
    })
    st.dataframe(tabla, hide_index=True, column_config={
        "Porcentaje": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1),
    })

# ---------------- Tabla ----------------
with st.expander("Todos los movimientos"):
    tabla = df.sort_values("fecha", ascending=False).copy()
    tabla["tipo"] = tabla["tipo"].map(TIPO_MOVIMIENTO)
    tabla["fecha"] = tabla["fecha"].dt.strftime("%d-%m-%Y")
    tabla["efecto"] = tabla["efecto"].map(lambda v: dinero(int(v)))
    st.dataframe(tabla[["fecha", "objetivo", "tipo", "efecto", "usuario", "descripcion"]], hide_index=True,
                 column_config={"fecha": "Fecha", "objetivo": "Propósito", "tipo": "Tipo", "efecto": "Monto",
                                "usuario": "Quién", "descripcion": "Descripción"})
    st.download_button("⬇️ Descargar CSV", df.drop(columns=["mes"]).to_csv(index=False).encode("utf-8"),
                       file_name="movimientos.csv", mime="text/csv")
