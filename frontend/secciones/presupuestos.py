"""Presupuestos: en qué piensas gastar lo que juntas, y cuánto gastaste de verdad."""

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from frontend import api
from frontend.comun import SERIES, avisar, dinero, espacio_actual, estilo, fecha_corta, grafico


def mostrar() -> None:
    espacio = espacio_actual()
    st.caption("Divide un propósito en partes (para un viaje: transporte, alojamiento, comida…) "
               "y registra lo que gastas para comparar.")

    try:
        objetivos = api.get(f"/api/espacios/{espacio['id']}/objetivos")
    except api.ErrorAPI as e:
        st.error(e.mensaje)
        return

    if not objetivos:
        st.info("Primero crea un propósito.", icon="🎯")
        return

    por_id = {o["id"]: o for o in objetivos}
    objetivo_id = st.selectbox("Propósito", list(por_id),
                               format_func=lambda i: f"{por_id[i]['icono'] or '🎯'} {por_id[i]['nombre']}")
    try:
        p = api.get(f"/api/objetivos/{objetivo_id}/presupuesto")
    except api.ErrorAPI as e:
        st.error(e.mensaje)
        return


    def hacer(funcion, *args, mensaje: str) -> None:
        try:
            funcion(*args)
        except api.ErrorAPI as e:
            st.error(e.mensaje)
        else:
            avisar(mensaje)
            st.rerun()


    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Meta del propósito", dinero(p["monto_meta"]), border=True)
    k2.metric("Planificado", dinero(p["total_planificado"]), border=True)
    k3.metric("Gastado", dinero(p["total_gastado"]), border=True)
    k4.metric("Sin asignar", dinero(p["sin_asignar"]), border=True,
              help="Parte de la meta que todavía no está en ningún ítem. Si es negativo, "
                   "planificaste más de lo que vas a juntar.")
    if p["excedidos"]:
        st.error("Te pasaste en: " + ", ".join(p["excedidos"]), icon="🔴")
    if p["sin_asignar"] < 0:
        st.warning(f"Planificaste {dinero(-p['sin_asignar'])} más que la meta.", icon="⚖️")

    izq, der = st.columns([1.3, 1], gap="large")

    with izq:
        if p["items"]:
            st.subheader("Planificado vs. gastado")
            categorias = [i["categoria"] for i in p["items"]]
            fig = go.Figure()
            fig.add_bar(x=categorias, y=[i["monto_planificado"] for i in p["items"]], name="Planificado",
                        marker_color=SERIES[0], marker_cornerradius=4, marker_line=dict(color="#ffffff", width=2),
                        hovertemplate="%{x}<br>Planificado: $%{y:,.0f}<extra></extra>")
            fig.add_bar(x=categorias, y=[i["gastado"] for i in p["items"]], name="Gastado",
                        marker_color=SERIES[1], marker_cornerradius=4, marker_line=dict(color="#ffffff", width=2),
                        hovertemplate="%{x}<br>Gastado: $%{y:,.0f}<extra></extra>")
            fig.update_layout(barmode="group")
            grafico(estilo(fig, alto=320))

            filas = [{
                "Ítem": i["categoria"], "Planificado": dinero(i["monto_planificado"]),
                "Gastado": dinero(i["gastado"]),
                "Diferencia": ("🔴 " if i["diferencia"] < 0 else "🟢 ") + dinero(i["diferencia"]),
                "Usado": min(i["gastado"] / i["monto_planificado"], 1) if i["monto_planificado"] else 0,
            } for i in p["items"]]
            st.dataframe(pd.DataFrame(filas), hide_index=True, column_config={
                "Usado": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1),
            })
            st.caption("🟢 sobra · 🔴 te pasaste")
        else:
            st.info("Este propósito todavía no tiene presupuesto. Agrega el primer ítem →", icon="🧾")

    with der:
        with st.form("nuevo_item", clear_on_submit=True):
            st.markdown("**➕ Nuevo ítem**")
            categoria = st.text_input("Nombre", placeholder="Transporte, alojamiento, comida…", max_chars=60)
            monto = st.number_input("Monto planificado", min_value=0, step=10000, value=0)
            if st.form_submit_button("Agregar", width="stretch"):
                hacer(api.post, f"/api/objetivos/{objetivo_id}/presupuesto",
                      {"categoria": categoria, "monto_planificado": int(monto)}, mensaje="Ítem agregado")

        if p["items"]:
            items = {i["id"]: i for i in p["items"]}
            with st.form("nuevo_gasto", clear_on_submit=True):
                st.markdown("**💸 Registrar un gasto**")
                item_id = st.selectbox("Ítem", list(items), format_func=lambda i: items[i]["categoria"])
                monto_gasto = st.number_input("Monto", min_value=1, step=1000, value=10000)
                fecha = st.date_input("Fecha", value=date.today(), max_value=date.today(), format="DD/MM/YYYY")
                descripcion = st.text_input("Descripción (opcional)")
                if st.form_submit_button("Registrar gasto", type="primary", width="stretch"):
                    datos = {"monto": int(monto_gasto), "fecha": fecha.isoformat()}
                    if descripcion.strip():
                        datos["descripcion"] = descripcion.strip()
                    hacer(api.post, f"/api/presupuesto/{item_id}/gastos", datos, mensaje="Gasto registrado")

            with st.expander("✏️ Cambiar o borrar un ítem"):
                elegido = st.selectbox("Ítem ", list(items), format_func=lambda i: items[i]["categoria"])
                nuevo_monto = st.number_input("Nuevo monto planificado", min_value=0, step=10000,
                                              value=items[elegido]["monto_planificado"], key=f"m{elegido}")
                a, b = st.columns(2)
                if a.button("Guardar", width="stretch"):
                    hacer(api.patch, f"/api/presupuesto/{elegido}", {"monto_planificado": int(nuevo_monto)},
                          mensaje="Ítem actualizado")
                if b.button("🗑️ Borrar", width="stretch", disabled=items[elegido]["cantidad_gastos"] > 0,
                            help="Solo se pueden borrar ítems sin gastos."):
                    hacer(api.delete, f"/api/presupuesto/{elegido}", mensaje="Ítem borrado")

    if p["gastos"]:
        st.subheader("Gastos registrados")
        nombres_items = {i["id"]: i["categoria"] for i in p["items"]}
        for gasto in reversed(p["gastos"]):
            c1, c2, c3, c4 = st.columns([1.2, 1.5, 3, 0.6], vertical_alignment="center")
            c1.write(fecha_corta(gasto["fecha"]))
            c2.write(f"**{dinero(gasto['monto'])}** · {nombres_items.get(gasto['item_id'], '')}")
            c3.caption(f"{gasto['descripcion'] or ''} — {gasto['usuario']}")
            if c4.button("🗑️", key=f"g{gasto['id']}", type="tertiary", help="Borrar (solo quien lo registró)"):
                hacer(api.delete, f"/api/gastos/{gasto['id']}", mensaje="Gasto borrado")
