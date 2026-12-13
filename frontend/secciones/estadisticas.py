"""Estadísticas con pandas y Plotly: cómo has ido ahorrando en el tiempo."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from frontend import api
from frontend.comun import (GRIS, MESES, ORIGENES, SERIES, TINTA, TIPO_MOVIMIENTO, colores_por_id, dinero,
                            espacio_actual, estilo, grafico)


def mostrar() -> None:
    espacio = espacio_actual()

    try:
        movimientos = api.get(f"/api/espacios/{espacio['id']}/movimientos")
        objetivos = api.get(f"/api/espacios/{espacio['id']}/objetivos", estado="todos")
    except api.ErrorAPI as e:
        st.error(e.mensaje)
        return

    if not movimientos:
        st.info("Aún no hay movimientos. Cuando registres aportes, aquí verás cómo avanzas.", icon="📊")
        return

    # ---------------- De JSON a DataFrame ----------------
    # Cada movimiento es un dict; una lista de dicts se convierte directo en tabla.
    df = pd.DataFrame(movimientos)
    df["fecha"] = pd.to_datetime(df["fecha"])
    df["mes"] = df["fecha"].dt.to_period("M").dt.to_timestamp()  # 2027-02-14 → 2027-02-01
    if "origen" not in df:  # por si el servidor aún no lo manda
        df["origen"] = None
    # Plata extra: de dónde vino. Lo demás es lo que apartaste según tu plan.
    df["de_donde"] = df["origen"].map(ORIGENES).fillna("🐷 Ahorro del plan")
    df.loc[df["descripcion"] == "Monto inicial", "de_donde"] = "💰 Ya lo tenía"  # al crear el propósito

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

    # ---------------- Torta: a qué se fue el dinero ----------------
    with der:
        st.subheader("¿A qué se fue tu dinero?")
        vista = st.segmented_control("Ver por", ["propósito", "categoría", "origen"], default="propósito",
                                     required=True, label_visibility="collapsed")
        if vista == "origen":
            # Solo lo que entró (aportes): ¿cuánto fue ahorro normal y cuánto plata extra?
            montos = df[df["tipo"] == "aporte"].groupby("de_donde")["monto"].sum()
            orden = ["🐷 Ahorro del plan", "💰 Ya lo tenía", *ORIGENES.values()]  # color fijo por origen
            color_de = {n: SERIES[orden.index(n)] for n in montos.index}
        elif vista == "propósito":
            montos = df.groupby("objetivo")["efecto"].sum()
            ids = {o["nombre"]: o["id"] for o in objetivos}
            paleta = colores_por_id(list(ids.values()))
            color_de = {nombre: paleta.get(ids.get(nombre), GRIS) for nombre in montos.index}
        else:
            categorias = {c["id"]: c for c in api.get("/api/categorias")}
            montos = df.groupby("categoria")["efecto"].sum()
            # El color sigue a la categoría (su posición en la lista fija), no a su tamaño
            orden = list(categorias)
            color_de = {c: SERIES[orden.index(c)] if orden.index(c) < len(SERIES) else GRIS for c in montos.index}
            montos.index = [f"{categorias[c]['icono']} {categorias[c]['nombre']}" for c in montos.index]
            color_de = {f"{categorias[c]['icono']} {categorias[c]['nombre']}": v for c, v in color_de.items()}

        montos = montos[montos > 0].sort_values(ascending=False)
        if montos.empty:
            st.info("Todavía no hay dinero en ningún propósito.")
        else:
            # Más de 6 tajadas ya no se distinguen: las más chicas se juntan en "Otros"
            if len(montos) > 6:
                otros = montos.iloc[5:].sum()
                montos = pd.concat([montos.iloc[:5], pd.Series({"Otros": otros})])
                color_de["Otros"] = GRIS
            total = int(montos.sum())
            fig = go.Figure(go.Pie(
                labels=montos.index, values=montos.values, hole=0.58, sort=False, direction="clockwise",
                marker=dict(colors=[color_de[n] for n in montos.index], line=dict(color="#ffffff", width=2)),
                textinfo="percent", textfont=dict(color="#ffffff", size=13), insidetextorientation="horizontal",
                hovertemplate="%{label}<br>$%{value:,.0f} · %{percent}<extra></extra>",
            ))
            fig.add_annotation(text=f"<b>{dinero(total)}</b><br><span style='font-size:11px'>en total</span>",
                               showarrow=False, font=dict(size=14, color=TINTA))
            estilo(fig, alto=400)
            # Leyenda abajo: en una columna angosta, a la derecha le quitaría espacio al círculo
            fig.update_layout(legend=dict(orientation="h", yanchor="top", y=-0.02, x=0.5, xanchor="center"),
                              margin=dict(l=8, r=8, t=8, b=8))
            grafico(fig)

    # ---------------- Tabla ----------------
    with st.expander("Todos los movimientos"):
        tabla = df.sort_values("fecha", ascending=False).copy()
        tabla["tipo"] = tabla["tipo"].map(TIPO_MOVIMIENTO)
        tabla["fecha"] = tabla["fecha"].dt.strftime("%d-%m-%Y")
        tabla["efecto"] = tabla["efecto"].map(lambda v: dinero(int(v)))
        st.dataframe(tabla[["fecha", "objetivo", "tipo", "efecto", "de_donde", "descripcion"]], hide_index=True,
                     column_config={"fecha": "Fecha", "objetivo": "Propósito", "tipo": "Tipo", "efecto": "Monto",
                                    "de_donde": "De dónde", "descripcion": "Descripción"})
        st.download_button("⬇️ Descargar CSV", df.drop(columns=["mes", "de_donde"]).to_csv(index=False).encode("utf-8"),
                           file_name="movimientos.csv", mime="text/csv")
