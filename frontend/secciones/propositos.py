"""Ahorros y deudas (propósitos): crear, ordenar por prioridad, registrar aportes y editar."""

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from frontend import api
from frontend.comun import TIPO_MOVIMIENTO, avisar, cuotas_desde_precio, dinero, espacio_actual, fecha_corta



@st.cache_data(ttl=3600)
def categorias() -> dict[str, dict]:
    """Las categorías casi nunca cambian: se piden una vez por hora (caché)."""
    return {c["id"]: c for c in api.get("/api/categorias")}



def nombre_categoria(id_: str) -> str:
    c = categorias()[id_]
    return f"{c['icono']} {c['nombre']}"


def campo_aporte_periodo(actual: int | None, clave: str) -> int | None:
    """Ahorro sin fecha: ¿cuánto quiere apartarle por período? (opcional)"""
    elegir = st.toggle("Quiero apartarle un monto fijo", value=actual is not None, key=f"fijo{clave}",
                       help="Con un monto fijo, compite por prioridad como los demás. "
                            "Sin él, recibe solo lo que sobre después de los demás.")
    if not elegir:
        return None
    return int(st.number_input("¿Cuánto por período (mes o semana)?", min_value=1,
                               value=actual or 20000, step=5000, key=f"monto_fijo{clave}"))


# ---------------- Cuotas ----------------
SABES = {
    "cantidad": "Precio y cuántas cuotas",
    "cuota": "Precio y cuánto pago por cuota",
    "ambos": "Cuota y cantidad",
}


def campos_cuotas() -> dict:
    """Pide lo que la persona sabe y calcula lo que falta: la cuota o la cantidad."""
    sabe = st.radio("¿Qué datos tienes?", list(SABES), format_func=SABES.get, horizontal=True)
    c1, c2 = st.columns(2)
    if sabe == "ambos":
        cuota = c1.number_input("Monto de cada cuota", min_value=1, value=20000, step=1000)
        cantidad = c2.number_input("Cantidad de cuotas", min_value=1, max_value=600, value=6)
        st.caption(f"Total a pagar: **{dinero(cuota * cantidad)}**")
        return {"monto_cuota": cuota, "cantidad_cuotas": cantidad}

    precio = c1.number_input("Precio total", min_value=1, value=120000, step=10000)
    if sabe == "cantidad":
        pedida = c2.number_input("Cantidad de cuotas", min_value=1, max_value=600, value=6)
        cuota, cantidad = cuotas_desde_precio(precio, cantidad=pedida)
    else:
        pedida = c2.number_input("¿Cuánto quieres pagar por cuota?", min_value=1, value=20000, step=1000)
        cuota, cantidad = cuotas_desde_precio(precio, cuota=pedida)

    if cantidad > 600:
        st.error("Eso daría más de 600 cuotas: sube el monto de cada cuota.")
        st.stop()
    resultado = f"📅 **{cantidad} cuota{'s' if cantidad != 1 else ''} de {dinero(cuota)}**"
    if sabe == "cuota" and cuota != pedida:
        resultado += f" (bajamos la cuota de {dinero(pedida)} para que todas sean iguales y calcen con el precio)"
    st.info(resultado)
    if cuota * cantidad != precio:
        st.caption(f"Total a pagar: **{dinero(cuota * cantidad)}** ({dinero(cuota * cantidad - precio)} más "
                   "que el precio, por redondear las cuotas a pesos enteros).")
    return {"monto_cuota": cuota, "cantidad_cuotas": cantidad}


# ---------------- Crear ----------------
@st.dialog("Nuevo propósito", width="medium")
def nuevo_proposito():
    tipo = st.segmented_control("¿Qué es?", ["ahorro", "pago"], default="ahorro", required=True,
                                format_func=lambda t: {"ahorro": "💰 Juntar un monto",
                                                       "pago": "📅 Pagar en cuotas"}[t])
    nombre = st.text_input("Nombre", placeholder="Viaje al sur, notebook, curso de inglés…", max_chars=80)
    categoria = st.selectbox("Categoría", list(categorias()), format_func=nombre_categoria,
                             index=list(categorias()).index("otro"))
    datos = {"tipo": tipo, "nombre": nombre, "categoria": categoria}

    if tipo == "ahorro":
        datos["monto_meta"] = st.number_input("¿Cuánto quieres juntar?", min_value=1, value=300000, step=10000)
        con_fecha = st.toggle("Tiene fecha límite", value=True,
                              help="Sin fecha, recibe solo lo que sobre después de los que tienen plazo.")
        if con_fecha:
            limite = st.date_input("¿Para cuándo?", value=date.today() + timedelta(days=180),
                                   min_value=date.today() + timedelta(days=1), format="DD/MM/YYYY")
            datos["fecha_limite"] = limite.isoformat()
        else:
            monto_fijo = campo_aporte_periodo(None, "nuevo")
            if monto_fijo:
                datos["aporte_periodo"] = monto_fijo
        datos["monto_inicial"] = st.number_input("¿Ya tienes algo juntado?", min_value=0, value=0, step=10000)
    else:
        datos.update(campos_cuotas())
        c3, c4 = st.columns(2)
        datos["fecha_primera_cuota"] = c3.date_input("Primera cuota", value=date.today() + timedelta(days=30),
                                                     format="DD/MM/YYYY").isoformat()
        datos["frecuencia_cuota"] = c4.selectbox("Cada cuánto", ["mensual", "semanal"])
        datos["monto_inicial"] = st.number_input("¿Ya pagaste o apartaste algo?", min_value=0, value=0, step=1000)

    if st.button("Crear", type="primary", width="stretch"):
        try:
            api.post(f"/api/espacios/{espacio_actual()['id']}/objetivos", datos)
        except api.ErrorAPI as e:
            st.error(e.mensaje)
        else:
            avisar(f"Propósito «{nombre}» creado")
            st.rerun()


# ---------------- Registrar un movimiento ----------------
@st.dialog("Registrar movimiento")
def registrar(objetivo: dict):
    st.markdown(f"{objetivo['icono'] or '🎯'} **{objetivo['nombre']}** · saldo {dinero(objetivo['saldo'])}")
    opciones = ["aporte", "correccion"] if objetivo["tipo"] == "pago" else ["aporte", "retiro", "correccion"]
    tipo = st.segmented_control("Tipo", opciones, default="aporte", required=True,
                                format_func=TIPO_MOVIMIENTO.get)
    if tipo == "correccion":
        st.caption("Una corrección arregla un error: positiva suma y negativa resta. "
                   "Los movimientos nunca se borran, así queda el historial completo.")
        monto = st.number_input("Monto (+ o −)", value=0, step=1000)
    else:
        sugerido = objetivo.get("proxima_cuota", {}) or {}
        monto = st.number_input("Monto", min_value=1, value=sugerido.get("monto", 10000), step=1000)
    fecha = st.date_input("Fecha", value=date.today(), max_value=date.today(), format="DD/MM/YYYY")
    descripcion = st.text_input("Descripción" + (" (obligatoria)" if tipo == "correccion" else " (opcional)"))

    if st.button("Guardar", type="primary", width="stretch"):
        datos = {"tipo": tipo, "monto": int(monto), "fecha": fecha.isoformat()}
        if descripcion.strip():
            datos["descripcion"] = descripcion.strip()
        try:
            respuesta = api.post(f"/api/objetivos/{objetivo['id']}/movimientos", datos)
        except api.ErrorAPI as e:
            st.error(e.mensaje)
        else:
            nuevo = respuesta["objetivo"]
            mensaje = f"Listo: {objetivo['nombre']} ahora tiene {dinero(nuevo['saldo'])}"
            if nuevo["falta"] == 0:
                mensaje += " 🎉 ¡Meta alcanzada! Puedes marcarlo como completado."
            avisar(mensaje)
            st.rerun()


# ---------------- Editar ----------------
@st.dialog("Editar propósito", width="medium")
def editar(objetivo: dict):
    cambios = {}
    nombre = st.text_input("Nombre", value=objetivo["nombre"], max_chars=80)
    categoria = st.selectbox("Categoría", list(categorias()), format_func=nombre_categoria,
                             index=list(categorias()).index(objetivo["categoria"]))
    if objetivo["tipo"] == "ahorro":
        meta = st.number_input("Meta", min_value=1, value=objetivo["monto_meta"], step=10000)
        con_fecha = st.toggle("Tiene fecha límite", value=objetivo["fecha_limite"] is not None)
        limite = None
        if con_fecha:
            actual = date.fromisoformat(objetivo["fecha_limite"]) if objetivo["fecha_limite"] else None
            limite = st.date_input("Fecha límite", value=actual or date.today() + timedelta(days=90),
                                   min_value=date.today() + timedelta(days=1), format="DD/MM/YYYY")
        else:
            fijo = campo_aporte_periodo(objetivo["aporte_periodo"], f"e{objetivo['id']}")
            if fijo != objetivo["aporte_periodo"]:
                cambios["aporte_periodo"] = fijo
        if meta != objetivo["monto_meta"]:
            cambios["monto_meta"] = int(meta)
        nueva_fecha = limite.isoformat() if limite else None
        if nueva_fecha != objetivo["fecha_limite"]:
            cambios["fecha_limite"] = nueva_fecha
        if nueva_fecha and objetivo["aporte_periodo"]:
            cambios["aporte_periodo"] = None  # con fecha, lo que pide sale de la fecha
    else:
        st.caption("En un pago, la meta y la fecha salen de las cuotas.")
    if nombre.strip() != objetivo["nombre"]:
        cambios["nombre"] = nombre.strip()
    if categoria != objetivo["categoria"]:
        cambios["categoria"] = categoria

    if st.button("Guardar cambios", type="primary", width="stretch", disabled=not cambios):
        try:
            api.patch(f"/api/objetivos/{objetivo['id']}", cambios)
        except api.ErrorAPI as e:
            st.error(e.mensaje)
        else:
            avisar("Cambios guardados")
            st.rerun()

    st.divider()
    c1, c2 = st.columns(2)
    if c1.button("✅ Marcar completado", width="stretch"):
        cambiar_estado(objetivo, "completado", "¡Felicitaciones! Propósito completado 🎉")
    if c2.button("🗄️ Archivar", width="stretch", help="Lo saca del plan sin borrar su historial."):
        cambiar_estado(objetivo, "archivado", "Propósito archivado")

    with st.expander("🗑️ Borrar propósito"):
        confirmar_borrado(objetivo)


def confirmar_borrado(objetivo: dict) -> None:
    """Pide confirmación antes de borrar. (Streamlit no permite abrir un diálogo dentro
    de otro, por eso esto se dibuja dentro del diálogo que ya está abierto.)"""
    st.warning("Se borra **para siempre**, con todo su historial de aportes y su presupuesto. "
               "Si solo quieres sacarlo del plan, mejor **archívalo**: eso se puede deshacer.", icon="⚠️")
    if objetivo["saldo"] > 0:
        st.error(f"Este propósito tiene **{dinero(objetivo['saldo'])}** juntados. Ese dinero sigue siendo "
                 "tuyo, pero dejará de aparecer en la app.", icon="💰")
    seguro = st.checkbox(f"Sí, quiero borrar «{objetivo['nombre']}»", key=f"seguro{objetivo['id']}")
    if st.button("Borrar definitivamente", type="primary", disabled=not seguro, width="stretch",
                 key=f"borrar{objetivo['id']}"):
        try:
            api.delete(f"/api/objetivos/{objetivo['id']}")
        except api.ErrorAPI as e:
            st.error(e.mensaje)
        else:
            avisar(f"«{objetivo['nombre']}» fue borrado")
            st.rerun()


@st.dialog("Borrar propósito")
def borrar(objetivo: dict):
    st.markdown(f"{objetivo['icono'] or '🎯'} **{objetivo['nombre']}**")
    confirmar_borrado(objetivo)


def cambiar_estado(objetivo: dict, estado: str, mensaje: str) -> None:
    try:
        api.patch(f"/api/objetivos/{objetivo['id']}", {"estado": estado})
    except api.ErrorAPI as e:
        st.error(e.mensaje)
    else:
        avisar(mensaje)
        st.rerun()


def mover(ids: list[int], posicion: int, paso: int) -> None:
    """Sube (paso=-1) o baja (paso=+1) un propósito en la fila de prioridades.

    Se usa como on_click: Streamlit la ejecuta ANTES de volver a dibujar la página,
    así que no hace falta st.rerun().
    """
    nuevo = ids.copy()
    nuevo[posicion], nuevo[posicion + paso] = nuevo[posicion + paso], nuevo[posicion]
    try:
        api.put(f"/api/espacios/{espacio_actual()['id']}/prioridades", {"orden": nuevo})
    except api.ErrorAPI as e:
        st.error(e.mensaje)


@st.dialog("Historial", width="large")
def historial(objetivo: dict):
    detalle = api.get(f"/api/objetivos/{objetivo['id']}")
    movimientos = detalle["movimientos"]
    if not movimientos:
        st.info("Todavía no hay movimientos.")
        return
    tabla = pd.DataFrame(movimientos)
    tabla["tipo"] = tabla["tipo"].map(TIPO_MOVIMIENTO)
    tabla["saldo"] = tabla["efecto"].cumsum()  # saldo después de cada movimiento
    tabla["fecha"] = tabla["fecha"].map(fecha_corta)
    for columna in ("efecto", "saldo"):
        tabla[columna] = tabla[columna].map(dinero)
    st.dataframe(tabla[["fecha", "tipo", "efecto", "saldo", "descripcion"]], hide_index=True,
                 column_config={"efecto": "Monto", "descripcion": "Descripción",
                                "fecha": "Fecha", "tipo": "Tipo", "saldo": "Saldo"})


# ---------------- La lista ----------------
def mostrar() -> None:
    """La lista de ahorros y deudas, en orden de prioridad."""
    try:
        todos = api.get(f"/api/espacios/{espacio_actual()['id']}/objetivos", estado="todos")
    except api.ErrorAPI as e:
        st.error(e.mensaje)
        return

    activos = [o for o in todos if o["estado"] == "activo"]
    otros = [o for o in todos if o["estado"] != "activo"]

    arriba_izq, arriba_der = st.columns([3, 1])
    arriba_izq.caption("El orden es la **prioridad**: cuando el dinero no alcanza, se reparte de arriba "
                       "hacia abajo. Usa ↑ ↓ para cambiarlo.")
    if arriba_der.button("➕ Nuevo propósito", type="primary", width="stretch"):
        nuevo_proposito()

    if not activos:
        st.info("No hay propósitos activos.", icon="🎯")

    ids = [o["id"] for o in activos]
    for posicion, o in enumerate(activos):
        with st.container(border=True):
            c_orden, c_info, c_acciones = st.columns([0.5, 4, 2.2], vertical_alignment="center")
            with c_orden:
                st.markdown(f"<div class='prioridad'>{o['prioridad']}</div>", unsafe_allow_html=True)
                sube, baja = st.columns(2)
                sube.button("↑", key=f"sube{o['id']}", disabled=posicion == 0, type="tertiary",
                            on_click=mover, args=(ids, posicion, -1), help="Subir prioridad")
                baja.button("↓", key=f"baja{o['id']}", disabled=posicion == len(ids) - 1, type="tertiary",
                            on_click=mover, args=(ids, posicion, 1), help="Bajar prioridad")
            with c_info:
                etiqueta = "📅 Pago en cuotas" if o["tipo"] == "pago" else "💰 Ahorro"
                st.markdown(f"#### {o['icono'] or '🎯'} {o['nombre']}")
                detalle = [etiqueta, categorias()[o["categoria"]]["nombre"]]
                if o["tipo"] == "pago":
                    detalle.append(f"{o['cuotas_pagadas']}/{o['cantidad_cuotas']} cuotas de {dinero(o['monto_cuota'])}")
                    if o["proxima_cuota"]:
                        detalle.append(f"próxima: {fecha_corta(o['proxima_cuota']['fecha'])}")
                elif o["fecha_limite"]:
                    detalle.append(f"para el {fecha_corta(o['fecha_limite'])}")
                elif o["aporte_periodo"]:
                    detalle.append(f"sin fecha · {dinero(o['aporte_periodo'])} por período")
                else:
                    detalle.append("sin fecha · recibe lo que sobre")
                st.caption(" · ".join(detalle))
                st.progress(o["porcentaje"] / 100,
                            text=f"{dinero(o['saldo'])} de {dinero(o['monto_meta'])} · faltan {dinero(o['falta'])}")
            with c_acciones:
                if st.button("➕ Registrar", key=f"reg{o['id']}", type="primary", width="stretch"):
                    registrar(o)
                a, b = st.columns(2)
                if a.button("📜", key=f"his{o['id']}", width="stretch", help="Ver historial"):
                    historial(o)
                if b.button("✏️", key=f"edi{o['id']}", width="stretch", help="Editar, completar, archivar o borrar"):
                    editar(o)

    if otros:
        with st.expander(f"Completados y archivados ({len(otros)})"):
            for o in otros:
                c1, c2, c3, c4 = st.columns([4, 2, 1.2, 0.5], vertical_alignment="center")
                estado = "✅ Completado" if o["estado"] == "completado" else "🗄️ Archivado"
                c1.markdown(f"{o['icono'] or '🎯'} **{o['nombre']}** · {estado}")
                c2.caption(f"{dinero(o['saldo'])} de {dinero(o['monto_meta'])}")
                if c3.button("Reactivar", key=f"rea{o['id']}", width="stretch"):
                    cambiar_estado(o, "activo", f"«{o['nombre']}» vuelve a estar activo (al final de la fila)")
                if c4.button("🗑️", key=f"bor{o['id']}", type="tertiary", help="Borrar para siempre"):
                    borrar(o)
