"""Inicio: cómo va cada propósito, qué apartar este período, la capacidad y el simulador."""

import streamlit as st

from frontend import api
from frontend.comun import FRECUENCIA, ORIGENES, avisar, dinero, espacio_actual, fecha_corta, rango_periodo
from frontend.secciones import plan as secciones_plan

espacio = espacio_actual()
st.title("🏠 Inicio")

try:
    objetivos = api.get(f"/api/espacios/{espacio['id']}/objetivos", estado="activo")
    plan = api.get(f"/api/espacios/{espacio['id']}/plan")
    yo = api.get("/api/yo")
except api.ErrorAPI as e:
    st.error(e.mensaje)
    st.stop()

unidad = FRECUENCIA[plan["frecuencia"]]
iconos = {o["id"]: o["icono"] or "🎯" for o in objetivos}


# ---------------- Lo principal: disponible, ahorrado y deuda ----------------
def guardar_disponible(monto: int) -> None:
    try:
        api.patch("/api/yo", {"disponible": int(monto)})
    except api.ErrorAPI as e:
        st.error(e.mensaje)
    else:
        avisar("Disponible actualizado")
        st.rerun()


ahorrado_total = sum(o["saldo"] for o in objetivos if o["tipo"] == "ahorro")
deuda_total = sum(o["monto_meta"] - o["saldo"] for o in objetivos if o["tipo"] == "pago")
c1, c2, c3 = st.columns(3)
with c1:
    st.metric("💵 Total disponible", dinero(yo["disponible"]), border=True,
              help="La plata libre que tienes. La escribes tú, y se le suma lo que sobra de cada mes.")
    with st.popover("✏️ Cambiar", width="stretch"):
        nuevo = st.number_input("¿Cuánto tienes disponible?", min_value=0, value=yo["disponible"], step=10000)
        if st.button("Guardar", type="primary", width="stretch", key="guardar_disponible"):
            guardar_disponible(nuevo)
c2.metric("🐷 Total ahorrado", dinero(ahorrado_total), border=True,
          help="Lo que llevas juntado en tus ahorros.")
c3.metric("📅 Total deuda", dinero(deuda_total), border=True,
          help="Lo que te falta pagar de tus pagos en cuotas.")


# ---------------- 🎁 Plata extra ----------------
DESTINOS = {"prioridad": "🥇 Por prioridad", "uno": "🎯 A un propósito",
            "mano": "✍️ Repartir a mano", "disponible": "💵 A mi disponible"}


@st.dialog("🎁 Me llegó plata extra", width="large")
def plata_extra() -> None:
    st.caption("Plata que llegó fuera de lo normal. Suma a tus propósitos, pero **no cuenta como "
               "lo que apartas cada mes**: lo del mes sigue igual y tus propósitos terminan antes.")
    c1, c2 = st.columns([1, 1.4])
    monto = c1.number_input("¿Cuánto llegó?", min_value=1, value=50000, step=5000)
    origen = c2.segmented_control("¿De dónde vino?", list(ORIGENES), default="regalo", required=True,
                                  format_func=ORIGENES.get)
    nota = st.text_input("Nota (opcional)", placeholder="Ej: lo que me regaló mi abuela", max_chars=120)

    con_falta = [o for o in objetivos if o["falta"] > 0]  # ya vienen en orden de prioridad
    opciones = list(DESTINOS) if con_falta else ["disponible"]
    destino = st.radio("¿A dónde va?", opciones, format_func=DESTINOS.get, horizontal=True)

    montos, al_disponible = {}, 0
    if destino == "prioridad":
        restante = monto
        for o in con_falta:  # llena el más importante primero, después el siguiente…
            dar = min(o["falta"], restante)
            if dar:
                montos[o["id"]] = dar
                restante -= dar
        al_disponible = restante
    elif destino == "uno":
        elegido = st.selectbox("Propósito", con_falta,
                               format_func=lambda o: f"{o['icono'] or '🎯'} {o['nombre']} (le faltan {dinero(o['falta'])})")
        montos[elegido["id"]] = min(monto, elegido["falta"])
        al_disponible = monto - montos[elegido["id"]]
    elif destino == "mano":
        for o in con_falta:
            valor = st.number_input(f"{o['icono'] or '🎯'} {o['nombre']}", min_value=0, max_value=o["falta"],
                                    value=0, step=5000, key=f"extra{o['id']}")
            if valor:
                montos[o["id"]] = int(valor)
        repartido = sum(montos.values())
        if repartido > monto:
            st.error(f"Repartiste {dinero(repartido)}, más de lo que llegó ({dinero(monto)}).")
            return
        al_disponible = monto - repartido
    else:
        al_disponible = monto

    # Qué va a pasar (lo calcula el servidor con el mismo planificador, sin guardar)
    cuerpo = {"origen": origen, "montos": {str(k): v for k, v in montos.items()},
              "disponible": int(al_disponible), "nota": nota or None}
    if montos:
        try:
            previa = api.post(f"/api/espacios/{espacio['id']}/extra", {**cuerpo, "vista_previa": True})
        except api.ErrorAPI as e:
            st.error(e.mensaje)
            return
        st.markdown("**Así queda:**")
        for efecto in previa["efectos"]:
            antes, despues = efecto["antes"] or {}, efecto["despues"] or {}
            linea = f"{iconos.get(efecto['id'], '🎯')} **{efecto['nombre']}** +{dinero(efecto['monto'])}"
            if despues.get("fecha_estimada") and antes.get("fecha_estimada") != despues["fecha_estimada"]:
                linea += (f" · termina el {fecha_corta(despues['fecha_estimada'])}"
                          f" (antes: {fecha_corta(antes['fecha_estimada']) if antes.get('fecha_estimada') else 'no alcanzaba'})")
            elif despues.get("este_periodo", 0) < antes.get("este_periodo", 0):
                linea += (f" · ahora pide {dinero(despues['este_periodo'])} por {unidad}"
                          f" (antes {dinero(antes['este_periodo'])})")
            st.markdown("- " + linea)
    if al_disponible:
        st.markdown(f"- 💵 **Disponible** +{dinero(al_disponible)}")

    if st.button(f"Guardar {dinero(monto)}", type="primary", width="stretch"):
        try:
            api.post(f"/api/espacios/{espacio['id']}/extra", cuerpo)
        except api.ErrorAPI as e:
            st.error(e.mensaje)
        else:
            avisar(f"🎁 Guardado: {dinero(monto)} de plata extra.")
            st.rerun()


if st.button("🎁 Me llegó plata extra", width="stretch"):
    plata_extra()

if not objetivos:
    st.info("Todavía no tienes propósitos. Crea el primero: un viaje, algo que quieras "
            "comprarte, una deuda que pagar en cuotas… o porque sí.", icon="🎯")
    st.page_link("frontend/paginas/propositos.py", label="Crear mi primer propósito", icon="➕")
    with st.container(border=True):
        secciones_plan.capacidad(espacio, plan)
    st.stop()

primero = plan["periodos"][0] if plan["periodos"] else None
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


# ---------------- Lo que sobra del período ----------------
def mostrar_sobrante(periodo: dict) -> None:
    """Lo que queda después del plan: a un ahorro sin fecha o al disponible."""
    usado = plan.get("sobrante_usado")
    if usado:
        a_donde = "tu disponible" if usado["destino"] == "disponible" else f"«{usado['destino']}»"
        st.caption(f"💚 Lo que sobró este {unidad} ({dinero(usado['monto'])}) se fue a {a_donde}.")
        return
    monto = periodo["sobrante"]
    if periodo["total_pendiente"] > 0:
        st.caption(f"💚 Sobran {dinero(monto)} este {unidad}: cuando apartes lo del plan "
                   "podrás pasarlos a tu disponible o a un ahorro.")
        return
    # Ahorros "porque sí": sin fecha y con algo que les falte
    porque_si = [o for o in objetivos if o["tipo"] == "ahorro" and not o["fecha_limite"]
                 and o["monto_meta"] > o["saldo"]]
    with st.container(border=True):
        st.markdown(f"💚 **Te sobraron {dinero(monto)} este {unidad}.** ¿Qué hacemos con ellos?")
        opciones = [o["id"] for o in porque_si] + ["disponible"]
        destino = st.radio(
            "Destino", opciones, label_visibility="collapsed",
            format_func=lambda d: "💵 Sumarlos a mi disponible" if d == "disponible"
            else f"{iconos.get(d, '🎯')} Ahorrarlos en «{next(o['nombre'] for o in porque_si if o['id'] == d)}»")
        if not porque_si:
            st.caption("No tienes ahorros sin fecha, así que van a tu disponible.")
        if st.button("Guardar", type="primary", width="stretch", key="usar_sobrante"):
            try:
                r = api.post(f"/api/espacios/{espacio['id']}/plan/sobrante", {"destino": destino})
            except api.ErrorAPI as e:
                st.error(e.mensaje)
            else:
                partes = []
                if r["al_objetivo"]:
                    partes.append(f"{dinero(r['al_objetivo'])} al ahorro")
                if r["al_disponible"]:
                    partes.append(f"{dinero(r['al_disponible'])} a tu disponible")
                avisar("Listo: " + " y ".join(partes) + ".")
                st.rerun()


# ---------------- Cifras secundarias, en una línea ----------------
estimadas = [r["fecha_estimada"] for r in plan["resumen"]]
linea = []
if primero:
    linea.append(f"Falta apartar este {unidad}: **{dinero(primero['total_pendiente'])}**")
linea.append("Todo listo en: **" + (fecha_corta(max(estimadas)) if estimadas and all(estimadas)
                                    else "no alcanza") + "**")
st.caption(" · ".join(linea))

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
            mostrar_sobrante(primero)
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
