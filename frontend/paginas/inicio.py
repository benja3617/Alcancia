"""Inicio: cómo va cada propósito, qué apartar este período, la capacidad y el simulador."""

import streamlit as st

from frontend import api
from frontend.comun import FRECUENCIA, avisar, dinero, espacio_actual, fecha_corta, rango_periodo
from frontend.secciones import plan as secciones_plan

espacio = espacio_actual()
st.title(f"🏠 {espacio['nombre']}")

try:
    objetivos = api.get(f"/api/espacios/{espacio['id']}/objetivos", estado="activo")
    plan = api.get(f"/api/espacios/{espacio['id']}/plan")
except api.ErrorAPI as e:
    st.error(e.mensaje)
    st.stop()

if not objetivos:
    st.info("Todavía no tienes propósitos. Crea el primero: un viaje, algo que quieras "
            "comprarte, una deuda que pagar en cuotas… o porque sí.", icon="🎯")
    st.page_link("frontend/paginas/propositos.py", label="Crear mi primer propósito", icon="➕")
    with st.container(border=True):
        secciones_plan.capacidad(espacio, plan)
    st.stop()

unidad = FRECUENCIA[plan["frecuencia"]]
primero = plan["periodos"][0] if plan["periodos"] else None
compartido = espacio["tipo"] == "compartido"
iconos = {o["id"]: o["icono"] or "🎯" for o in objetivos}
# Los que piden su propio monto (con fecha, pago, o monto elegido) pueden quedar "cortos";
# un ahorro sin fecha ni monto solo recibe lo que sobra
compiten = {o["id"] for o in objetivos if o["tipo"] == "pago" or o["fecha_limite"] or o["aporte_periodo"]}


# ---------------- El botón "Ahorrado" ----------------
@st.dialog("💰 Ahorrado", width="medium")
def ahorrado(periodo: dict) -> None:
    asignaciones = [a for a in periodo["asignaciones"] if a["asignado"] > 0]
    total = periodo["total_pendiente"]
    st.markdown(f"Según el plan, este {unidad} falta apartar **{dinero(total)}**:")
    for a in asignaciones:
        if a["pendiente"]:
            st.markdown(f"- {iconos.get(a['id'], '🎯')} {a['nombre']}: {dinero(a['pendiente'])}")

    logrado = st.radio("¿Lograste apartarlo todo?", ["si", "no"], horizontal=True,
                       format_func={"si": "✅ Sí, todo", "no": "⏳ No me alcanzó"}.get)
    if logrado == "si":
        if st.button(f"Registrar {dinero(total)}", type="primary", width="stretch"):
            enviar({"modo": "completo"})
        return

    forma = st.segmented_control(
        "¿Cómo lo registramos?", ["prioridad", "manual"], default="prioridad", required=True,
        format_func={"prioridad": "🥇 Pagar prioridades primero", "manual": "✍️ Montos manuales"}.get)

    if forma == "prioridad":
        monto = st.number_input("¿Cuánto lograste apartar?", min_value=1, max_value=max(total, 1),
                                value=max(total // 2, 1), step=1000)
        # Vista previa: se llena en orden de prioridad, igual que lo hará el servidor
        restante = monto
        for a in asignaciones:
            if not a["pendiente"]:
                continue
            dar = min(a["pendiente"], restante)
            restante -= dar
            if dar == a["pendiente"]:
                st.markdown(f"✅ {a['nombre']}: {dinero(dar)} — cubierto")
            elif dar > 0:
                st.markdown(f"🟡 {a['nombre']}: {dinero(dar)} — quedan {dinero(a['pendiente'] - dar)} pendientes")
            else:
                st.markdown(f"⏳ {a['nombre']}: queda pendiente ({dinero(a['pendiente'])})")
        if st.button(f"Registrar {dinero(monto)}", type="primary", width="stretch"):
            enviar({"modo": "prioridad", "monto": int(monto)})
    else:
        st.caption("Escribe cuánto pusiste en cada uno (0 si nada).")
        montos = {}
        for a in asignaciones:
            montos[str(a["id"])] = int(st.number_input(
                f"{iconos.get(a['id'], '🎯')} {a['nombre']}", min_value=0, value=a["pendiente"],
                step=1000, key=f"manual{a['id']}"))
        suma = sum(montos.values())
        if st.button(f"Registrar {dinero(suma)}", type="primary", width="stretch", disabled=suma == 0):
            enviar({"modo": "manual", "montos": montos})


def enviar(cuerpo: dict) -> None:
    try:
        respuesta = api.post(f"/api/espacios/{espacio['id']}/plan/registrar", cuerpo)
    except api.ErrorAPI as e:
        st.error(e.mensaje)
        return
    nuevo = respuesta["plan"]["periodos"][0]["total_pendiente"] if respuesta["plan"]["periodos"] else 0
    mensaje = f"Registrado: {dinero(respuesta['total'])} en {len(respuesta['registrados'])} propósito(s)."
    mensaje += f" Quedan pendientes {dinero(nuevo)}." if nuevo else f" ¡Este {unidad} está cumplido! 🎉"
    avisar(mensaje)
    st.rerun()


# ---------------- Cifras principales ----------------
juntado = sum(o["saldo"] for o in objetivos)
meta = sum(o["monto_meta"] for o in objetivos)
estimadas = [r["fecha_estimada"] for r in plan["resumen"]]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Llevas juntado", dinero(juntado), border=True)
c2.metric("Te falta", dinero(meta - juntado), border=True)
c3.metric(f"Falta apartar este {unidad}", dinero(primero["total_pendiente"]) if primero else dinero(0),
          border=True, help=f"Lo que el plan reparte este {unidad}, menos lo que ya aportaste desde el "
                            f"comienzo del {unidad}.")
c4.metric("Todo listo en", fecha_corta(max(estimadas)) if estimadas and all(estimadas) else "No alcanza",
          border=True, help="Cuándo se completaría el último propósito, siguiendo el plan.")

atrasados = [r for r in plan["resumen"] if r["cumple_plazo"] is False]
if plan["capacidad"] is None:
    st.warning(f"Aún no dices cuánto puedes apartar por {unidad}. El plan muestra lo que "
               f"**haría falta**: {dinero(plan['necesario_primer_periodo'])} este {unidad}.", icon="💡")
elif plan["alcanza"] is False:
    st.warning(f"Para tener todo al día este {unidad} harían falta "
               f"{dinero(plan['necesario_primer_periodo'])} y hay {dinero(plan['capacidad'])}. "
               "Se reparte según las prioridades.", icon="⚖️")
if atrasados:
    st.error(f"{len(atrasados)} propósito(s) no llegan a su fecha: "
             + ", ".join(r["nombre"] for r in atrasados) + ".", icon="⚠️")
if plan["llega_al_horizonte"]:
    st.error("Con esta capacidad hay propósitos que no se completan en 10 años.", icon="⛔")

# ---------------- Cómo va cada propósito (lo primero que se ve) ----------------
st.subheader("Tus propósitos")
resumen = {r["id"]: r for r in plan["resumen"]}
columnas = st.columns(2, gap="medium")
for i, o in enumerate(objetivos):
    r = resumen.get(o["id"], {})
    with columnas[i % 2], st.container(border=True):
        st.markdown(f"{o['icono'] or '🎯'} **{o['nombre']}** · prioridad {o['prioridad']}")
        st.progress(o["porcentaje"] / 100,
                    text=f"{dinero(o['saldo'])} de {dinero(o['monto_meta'])} ({o['porcentaje']}%)")
        if r.get("cumple_plazo") is True:
            st.caption(f"✅ Llega a tiempo · estimado {fecha_corta(r['fecha_estimada'])}")
        elif r.get("cumple_plazo") is False:
            estimado = fecha_corta(r["fecha_estimada"]) if r.get("fecha_estimada") else "no alcanza"
            st.caption(f"⚠️ Atrasado · límite {fecha_corta(r['fecha_limite'])}, estimado {estimado}")
        elif r.get("fecha_estimada") and o["aporte_periodo"]:
            st.caption(f"Sin fecha · {dinero(o['aporte_periodo'])} por {unidad} · "
                       f"estimado {fecha_corta(r['fecha_estimada'])}")
        elif r.get("fecha_estimada"):
            st.caption(f"Sin fecha límite · estimado {fecha_corta(r['fecha_estimada'])}")
        elif o["aporte_periodo"]:
            st.caption(f"Sin fecha · {dinero(o['aporte_periodo'])} por {unidad}")
        else:
            st.caption("Sin fecha límite · recibe lo que sobre")

# ---------------- Qué hacer este período ----------------
st.subheader(f"Este {unidad}")
izquierda, derecha = st.columns([1.6, 1], gap="large")
with izquierda:
    if primero is None:
        st.success("¡Todo está completo! 🎉")
    else:
        st.caption(f"{rango_periodo(primero)} · plan: {dinero(primero['total_asignado'])}")
        if compartido and plan["integrantes"] > 1:
            st.info(f"Son {plan['integrantes']}: a cada uno le tocan **{dinero(primero['por_persona'])}** "
                    f"este {unidad}" + (f" (faltan {dinero(primero['pendiente_por_persona'])} por persona)."
                                        if primero["total_pendiente"] else "."), icon="👥")
        for a in primero["asignaciones"]:
            if a["asignado"] == 0 and a["aportado"] == 0:
                continue
            with st.container(border=True):
                col_a, col_b = st.columns([3, 2])
                col_a.markdown(f"{iconos.get(a['id'], '🎯')} **{a['nombre']}**")
                col_b.markdown(f"<div class='monto'>{dinero(a['asignado'])}</div>", unsafe_allow_html=True)
                if a["pendiente"] == 0:
                    st.caption("✅ Listo este " + unidad)
                elif a["aportado"] > 0:
                    st.caption(f"⏳ Llevas {dinero(a['aportado'])}: faltan {dinero(a['pendiente'])}")
                else:
                    st.caption("⏳ Pendiente")
                corto = a["pedido"] - a["asignado"] if a["id"] in compiten else 0
                if corto > 0:
                    st.caption(f"⚠️ Necesitaba {dinero(a['pedido'])} para ir al día: no alcanzó por {dinero(corto)}")
        if primero["sobrante"]:
            st.caption(f"💚 Sobran {dinero(primero['sobrante'])} este {unidad}: quedan libres.")
        for aviso in primero["avisos"]:
            if "cuota" in aviso:
                st.error(aviso, icon="📅")

        if primero["total_pendiente"] > 0:
            if st.button("💰 Ahorrado", type="primary", width="stretch",
                         help="Registra de una vez lo que apartaste este " + unidad):
                ahorrado(primero)
        else:
            st.success(f"Este {unidad} ya está cumplido. ¡Bien! 🎉", icon="✅")

with derecha, st.container(border=True):
    secciones_plan.capacidad(espacio, plan)

# ---------------- Lo de más detalle, cerrado por defecto ----------------
if plan["periodos"]:
    with st.expander(f"📅 Ver el plan {unidad} a {unidad}"):
        secciones_plan.mes_a_mes(espacio, plan, objetivos)
with st.expander("🧪 Simulador: ¿y si…?"):
    secciones_plan.simulador(espacio, plan, objetivos)
