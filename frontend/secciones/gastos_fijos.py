"""Gastos fijos: lo que se repite (arriendo, luz, isapre, contribuciones, permiso de circulación…).

Cada uno vence cada cierto número de meses. La app lo reparte al mes (lo anual dividido
en 12) para saber cuánto cuesta vivir, y arma el calendario de los próximos 12 meses.
"""

from datetime import date

import pandas as pd
import streamlit as st

from frontend import api
from frontend.comun import FRECUENCIA_GASTO, MESES, MESES_LARGOS, avisar, dinero, fecha_corta

def hacer(funcion, ruta: str, cuerpo: dict | None, mensaje: str) -> None:
    try:
        funcion(ruta, cuerpo) if cuerpo is not None else funcion(ruta)
    except api.ErrorAPI as e:
        st.error(e.mensaje)
    else:
        avisar(mensaje)
        st.rerun()


def campos(prefijo: str, gasto: dict | None = None) -> dict:
    """Los campos de un gasto (vacíos para uno nuevo, o con sus datos para editarlo)."""
    gasto = gasto or {}
    nombre = st.text_input("Nombre", value=gasto.get("nombre", ""), placeholder="Ej: Luz, Isapre, Contribuciones",
                           key=f"{prefijo}nombre", max_chars=60)
    c1, c2 = st.columns(2)
    monto = c1.number_input("Monto cada vez", min_value=1, step=1000, value=gasto.get("monto", 10000),
                            key=f"{prefijo}monto")
    frecuencia = c2.selectbox("¿Cada cuánto?", list(FRECUENCIA_GASTO), format_func=FRECUENCIA_GASTO.get,
                              index=list(FRECUENCIA_GASTO).index(gasto.get("frecuencia", "mensual")),
                              key=f"{prefijo}frecuencia")
    c3, c4 = st.columns(2)
    dia = c3.number_input("Día en que vence", min_value=1, max_value=31, value=gasto.get("dia", 5),
                          key=f"{prefijo}dia")
    mes_inicio = gasto.get("mes_inicio", date.today().month)
    if frecuencia != "mensual":
        mes_inicio = c4.selectbox("Un mes en que vence", range(1, 13), index=mes_inicio - 1,
                                  format_func=lambda m: MESES_LARGOS[m - 1].capitalize(), key=f"{prefijo}mes",
                                  help="Por ejemplo, para las contribuciones: abril.")
    return {"nombre": nombre.strip(), "monto": int(monto), "frecuencia": frecuencia,
            "dia": int(dia), "mes_inicio": int(mes_inicio)}


def mostrar() -> None:
    """Mis gastos fijos, agregarlos y el calendario de 12 meses."""
    try:
        datos = api.get("/api/gastos-fijos")
    except api.ErrorAPI as e:
        st.error(e.mensaje)
        return

    gastos, calendario = datos["gastos"], datos["calendario"]

    # ---------------- Resumen ----------------
    c1, c2 = st.columns(2)
    c1.metric("💸 Te cuesta vivir al mes", dinero(datos["mensual"]), border=True,
              help="La suma de tus gastos fijos, con lo que no es mensual repartido. Ej: un permiso de "
                   "circulación de $120.000 al año cuenta $10.000 al mes.")
    este_mes = date.today().strftime("%Y-%m")
    del_mes = [v for v in calendario if v["mes"] == este_mes]
    pagados = [v for v in del_mes if v["pagado"] is not None]
    c2.metric(f"✓ Pagados en {MESES_LARGOS[date.today().month - 1]}", f"{len(pagados)} de {len(del_mes)}", border=True)
    diferencia = sum(v["pagado"] - v["estimado"] for v in pagados)
    if diferencia:
        st.caption(f"Lo que ya pagaste este mes costó {dinero(abs(diferencia))} "
                   f"{'más' if diferencia > 0 else 'menos'} de lo estimado.")

    # ---------------- Agregar ----------------
    with st.expander("➕ Agregar un gasto fijo", expanded=not gastos):
        nuevo = campos("nuevo")
        if st.button("Agregar", type="primary", disabled=not nuevo["nombre"]):
            hacer(api.post, "/api/gastos-fijos", nuevo, f"Agregado: {nuevo['nombre']}")

    if not gastos:
        return

    izquierda, derecha = st.columns([1, 1.2], gap="large")

    # ---------------- Mis gastos ----------------
    with izquierda:
        st.subheader("Mis gastos")
        for x in gastos:
            with st.container(border=True):
                a, b = st.columns([3, 1], vertical_alignment="center")
                cada = FRECUENCIA_GASTO[x["frecuencia"]].lower()
                extra = f" · {dinero(x['mensual'])} al mes" if x["frecuencia"] != "mensual" else ""
                a.markdown(f"**{x['nombre']}** · {dinero(x['monto'])}  \n"
                           f"<span style='color:#666'>{cada}, el día {x['dia']}{extra}</span>",
                           unsafe_allow_html=True)
                with b.popover("Editar", width="stretch", key=f"popeditar{x['id']}"):
                    cambios = campos(f"editar{x['id']}", x)
                    if st.button("Guardar", type="primary", width="stretch", key=f"guardar{x['id']}"):
                        hacer(api.patch, f"/api/gastos-fijos/{x['id']}", cambios, "Cambios guardados")
                    if st.button("🗑️ Borrar", width="stretch", key=f"borrar{x['id']}"):
                        hacer(api.delete, f"/api/gastos-fijos/{x['id']}", None, f"Borrado: {x['nombre']}")

    # ---------------- Los próximos 12 meses ----------------
    with derecha:
        st.subheader("Los próximos 12 meses")
        st.caption("Así ves con tiempo los meses pesados (contribuciones, permiso de circulación…).")
        df = pd.DataFrame(calendario)
        por_mes = df.groupby("mes")["estimado"].sum()
        promedio = datos["mensual"]
        filas = []
        for mes, total in por_mes.items():
            anio, m = (int(n) for n in mes.split("-"))
            nombres = ", ".join(df.loc[df["mes"] == mes, "nombre"])
            aviso = "⚠️ " if total > promedio else ""
            filas.append({"Mes": f"{aviso}{MESES[m - 1]} {anio}", "Total": dinero(int(total)), "Qué vence": nombres})
        st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")
        st.caption(f"⚠️ = un mes que cuesta más que tu costo mensual ({dinero(promedio)}). "
                   "Lo que apartas cada mes para lo anual es justo para esos meses.")

        st.subheader("Este mes")
        for v in del_mes:
            estado = (f"✓ pagado {dinero(v['pagado'])}" if v["pagado"] is not None
                      else ("🔴 atrasado" if v["atrasado"] else f"vence el {fecha_corta(v['fecha'])}"))
            a, b = st.columns([3, 1], vertical_alignment="center")
            a.markdown(f"**{v['nombre']}** · {dinero(v['estimado'])} · {estado}")
            if v["pagado"] is not None:
                if b.button("Deshacer", key=f"deshacer{v['gasto_id']}", width="stretch"):
                    hacer(api.delete, f"/api/gastos-fijos/{v['gasto_id']}/pagos/{v['mes']}", None, "Pago deshecho")
            else:
                with b.popover("Pagado ✓", width="stretch", key=f"pop{v['gasto_id']}"):
                    real = st.number_input("¿Cuánto pagaste?", min_value=1, value=v["estimado"], step=1000,
                                           key=f"real{v['gasto_id']}")
                    if st.button("Guardar", type="primary", width="stretch", key=f"pagar{v['gasto_id']}"):
                        hacer(api.post, f"/api/gastos-fijos/{v['gasto_id']}/pagos",
                              {"mes": v["mes"], "monto": int(real)}, f"✓ {v['nombre']} pagado")
