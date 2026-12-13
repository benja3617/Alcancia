"""Inicio: cuánto te queda este mes, tus próximos pagos y cómo van tus propósitos."""

from datetime import date

import streamlit as st

from frontend import api
from frontend.comun import (BIEN, FRECUENCIA, MAL, MESES_LARGOS, ORIGENES_INGRESO, avisar, dinero,
                            espacio_actual, fecha_corta, rango_periodo)
from frontend.secciones import plan as secciones_plan

espacio = espacio_actual()
st.title("🏠 Inicio")

try:
    objetivos = api.get(f"/api/espacios/{espacio['id']}/objetivos", estado="activo")
    plan = api.get(f"/api/espacios/{espacio['id']}/plan")
    cuadre = api.get(f"/api/espacios/{espacio['id']}/cuadre")
except api.ErrorAPI as e:
    st.error(e.mensaje)
    st.stop()

unidad = FRECUENCIA[plan["frecuencia"]]
iconos = {o["id"]: o["icono"] or "🎯" for o in objetivos}


def hacer(funcion, ruta: str, cuerpo: dict | None, mensaje: str) -> None:
    """Llama a la API; si sale bien, avisa y recarga la página."""
    try:
        funcion(ruta, cuerpo) if cuerpo is not None else funcion(ruta)
    except api.ErrorAPI as e:
        st.error(e.mensaje)
    else:
        avisar(mensaje)
        st.rerun()


# ---------------- Lo principal: cuánto te queda este mes ----------------
queda = cuadre["te_quedan"]
hasta = date.fromisoformat(cuadre["hasta"])
sin_ingresos = cuadre["ingresos"]["total"] == 0 and cuadre["capacidad"]["ingreso_esperado"] is None

izquierda, derecha = st.columns([1.5, 1], gap="large")
with izquierda, st.container(border=True):
    if sin_ingresos:
        st.markdown("<div class='cuadre'><div class='cuadre-titulo'>¿Cuánto te queda este mes?</div>"
                    "<div class='cuadre-monto'>—</div></div>", unsafe_allow_html=True)
        st.info("Para calcularlo, dime cuánto te entra: tu **sueldo** (en Cuenta) o lo que te llega "
                "con **💵 Me entró plata**.", icon="💡")
        st.page_link("frontend/paginas/cuenta.py", label="Poner mi sueldo", icon="⚙️")
    else:
        titulo = "Te quedan para el día a día" if queda >= 0 else "Te faltan este mes"
        st.markdown(
            f"<div class='cuadre'><div class='cuadre-titulo'>{titulo}</div>"
            f"<div class='cuadre-monto' style='color:{BIEN if queda >= 0 else MAL}'>{dinero(abs(queda))}</div>"
            f"<div class='cuadre-sub'>hasta el {hasta.day} de {MESES_LARGOS[hasta.month - 1]}</div></div>",
            unsafe_allow_html=True)

    with st.expander("🧮 ¿De dónde sale?"):
        ing, fijos = cuadre["ingresos"], cuadre["fijos"]
        filas = []
        if ing["sueldo"]:
            filas.append(("Sueldo", ing["sueldo"]))
        if ing["registrados"]:
            filas.append(("Otros ingresos del mes", ing["registrados"]))
        filas.append(("− Gastos fijos (lo anual repartido en 12)", -fijos["mensual"]))
        if fijos["ajuste"]:
            texto = "más" if fijos["ajuste"] > 0 else "menos"
            filas.append((f"− Lo que tus gastos ya pagados costaron de {texto}", -fijos["ajuste"]))
        filas.append(("− Metas y cuotas de este mes (el plan)", -cuadre["plan_mes"]))
        tabla = "| | |\n|---|---:|\n" + "".join(f"| {a} | {dinero(b)} |\n" for a, b in filas)
        tabla += f"| **= {'Te quedan' if queda >= 0 else 'Te faltan'}** | **{dinero(abs(queda))}** |\n"
        st.markdown(tabla)

        cap = cuadre["capacidad"]
        if cap["capacidad"] is not None:
            fuente = {"sueldo": "tu sueldo", "promedio": "el promedio de lo que te entró los últimos meses",
                      "este_mes": "lo que te ha entrado este mes"}[cap["fuente"]]
            st.caption(f"Para el plan se cuenta con {dinero(cap['ingreso_esperado'])} al mes ({fuente}). "
                       f"Menos tus gastos fijos quedan {dinero(cap['libre'])}, y el **{cap['porcentaje']}%** "
                       f"va a metas y cuotas: **{dinero(cap['capacidad'])} por {unidad}**. "
                       "El porcentaje se cambia en Cuenta.")
        if ing["lista"]:
            st.markdown("**Lo que te entró este mes**")
            for x in ing["lista"]:
                a, b = st.columns([5, 1])
                a.markdown(f"{ORIGENES_INGRESO.get(x['origen'], x['origen'])} · {dinero(x['monto'])} · "
                           f"{fecha_corta(x['fecha'])}" + (f" · {x['descripcion']}" if x["descripcion"] else ""))
                if b.button("🗑️", key=f"borrar_ingreso{x['id']}", help="Borrar este ingreso"):
                    hacer(api.delete, f"/api/ingresos/{x['id']}", None, "Ingreso borrado")

with derecha:
    ahorrado_total = sum(o["saldo"] for o in objetivos if o["tipo"] == "ahorro")
    deuda_total = sum(o["monto_meta"] - o["saldo"] for o in objetivos if o["tipo"] == "pago")
    st.metric("🐷 Total ahorrado", dinero(ahorrado_total), border=True,
              help="Lo que llevas juntado en tus ahorros.")
    st.metric("📅 Total deuda", dinero(deuda_total), border=True,
              help="Lo que te falta pagar de tus pagos en cuotas.")


# ---------------- 💵 Me entró plata ----------------
DESTINOS = {"prioridad": "🥇 Por prioridad", "uno": "🎯 A un propósito", "mano": "✍️ Repartir a mano"}


@st.dialog("💵 Me entró plata", width="large")
def me_entro_plata() -> None:
    origen = st.segmented_control("¿De dónde?", list(ORIGENES_INGRESO), default="pago", required=True,
                                  format_func=ORIGENES_INGRESO.get)
    c1, c2 = st.columns([1, 1.8])
    monto = int(c1.number_input("¿Cuánto?", min_value=1, value=50000, step=5000))
    nota = c2.text_input("Nota (opcional)", placeholder="Ej: diseño para la panadería", max_chars=120)

    con_falta = [o for o in objetivos if o["falta"] > 0]  # ya vienen en orden de prioridad
    para = "mes"
    if con_falta:
        para = st.radio("¿Para qué es?", ["mes", "metas"], horizontal=True, format_func={
            "mes": "💵 Para mi mes", "metas": "🎯 Extra: directo a mis metas"}.get)
    if para == "mes":
        st.caption("Se suma a tus ingresos del mes: sube lo que te queda.")
        if st.button(f"Guardar {dinero(monto)}", type="primary", width="stretch"):
            hacer(api.post, "/api/ingresos", {"monto": monto, "origen": origen, "descripcion": nota or None},
                  f"💵 Guardado: te entraron {dinero(monto)}.")
        return

    st.caption("Va directo a tus propósitos y **no cuenta como lo que apartas cada mes**: "
               "lo del mes sigue igual y tus propósitos terminan antes.")
    destino = st.radio("¿Cómo lo repartimos?", list(DESTINOS), format_func=DESTINOS.get, horizontal=True)
    montos = {}
    if destino == "prioridad":
        restante = monto
        for o in con_falta:  # llena el más importante primero, después el siguiente…
            dar = min(o["falta"], restante)
            if dar:
                montos[o["id"]] = dar
                restante -= dar
    elif destino == "uno":
        elegido = st.selectbox("Propósito", con_falta,
                               format_func=lambda o: f"{o['icono'] or '🎯'} {o['nombre']} (le faltan {dinero(o['falta'])})")
        montos[elegido["id"]] = min(monto, elegido["falta"])
    else:
        for o in con_falta:
            valor = st.number_input(f"{o['icono'] or '🎯'} {o['nombre']}", min_value=0, max_value=o["falta"],
                                    value=0, step=5000, key=f"extra{o['id']}")
            if valor:
                montos[o["id"]] = int(valor)
        if sum(montos.values()) > monto:
            st.error(f"Repartiste {dinero(sum(montos.values()))}, más de lo que llegó ({dinero(monto)}).")
            return
    al_mes = monto - sum(montos.values())

    # Las metas no guardan "pago" como origen: un pago que va a metas cuenta como "otro"
    cuerpo = {"origen": "otro" if origen == "pago" else origen, "montos": {str(k): v for k, v in montos.items()},
              "al_mes": al_mes, "nota": nota or None}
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
    if al_mes:
        st.markdown(f"- 💵 **A tu mes** +{dinero(al_mes)} (lo que no cupo en tus metas)")
    if st.button(f"Guardar {dinero(monto)}", type="primary", width="stretch"):
        hacer(api.post, f"/api/espacios/{espacio['id']}/extra", cuerpo, f"🎁 Guardado: {dinero(monto)} a tus metas.")


if st.button("💵 Me entró plata", type="primary", width="stretch"):
    me_entro_plata()


# ---------------- Próximos pagos ----------------
def pagar(v: dict) -> None:
    with st.popover("Pagado ✓", width="stretch", key=f"pop{v['gasto_id']}{v['mes']}"):
        real = st.number_input("¿Cuánto pagaste?", min_value=1, value=v["estimado"], step=1000,
                               key=f"real{v['gasto_id']}{v['mes']}")
        if st.button("Guardar", type="primary", width="stretch", key=f"pagar{v['gasto_id']}{v['mes']}"):
            hacer(api.post, f"/api/gastos-fijos/{v['gasto_id']}/pagos", {"mes": v["mes"], "monto": int(real)},
                  f"✓ {v['nombre']} pagado")


pendientes = [v for v in cuadre["vencimientos"] if v["pagado"] is None]
st.subheader("Próximos pagos")
if not cuadre["fijos"]["detalle"]:
    st.caption("Agrega tus gastos fijos (arriendo, luz, isapre, contribuciones…) para que la app sepa "
               "cuánto te cuesta vivir cada mes y te avise lo que viene.")
    st.page_link("frontend/paginas/mi_plata.py", label="Agregar gastos fijos (en Mi plata)", icon="🧾")
else:
    for v in pendientes[:3]:
        with st.container(border=True):
            a, b = st.columns([3, 1], vertical_alignment="center")
            marca = "🔴 Atrasado · " if v["atrasado"] else ""
            a.markdown(f"{marca}**{v['nombre']}** · {dinero(v['estimado'])}  \n"
                       f"<span style='color:#666'>vence el {fecha_corta(v['fecha'])}</span>",
                       unsafe_allow_html=True)
            with b:
                pagar(v)
    if not pendientes:
        st.success("No tienes pagos pendientes en los próximos 12 meses.", icon="✅")
    st.page_link("frontend/paginas/mi_plata.py", label="Ver a dónde se va mi plata", icon="💸")


# ---------------- Propósitos ----------------
if not objetivos:
    st.info("Todavía no tienes propósitos. Crea el primero: un viaje, algo que quieras "
            "comprarte, una deuda que pagar en cuotas… o porque sí.", icon="🎯")
    st.page_link("frontend/paginas/mi_plata.py", label="Crear mi primer propósito (en Mi plata)", icon="➕")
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


# ---------------- Avisos del plan ----------------
atrasados = [r for r in plan["resumen"] if r["cumple_plazo"] is False]
if plan["capacidad"] is not None and plan["alcanza"] is False:
    st.warning(f"Para tener todo al día este {unidad} harían falta "
               f"{dinero(plan['necesario_primer_periodo'])} y hay {dinero(plan['capacidad'])} para metas y cuotas. "
               "Se reparte según las prioridades. Puedes subir el % en Cuenta.", icon="⚖️")
if atrasados:
    st.error(f"{len(atrasados)} propósito(s) no llegan a su fecha: "
             + ", ".join(r["nombre"] for r in atrasados) + ".", icon="⚠️")
if plan["llega_al_horizonte"]:
    st.error("Con lo que apartas hay propósitos que no se completan en 10 años.", icon="⛔")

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
with st.container():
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
        for aviso in primero["avisos"]:
            if "cuota" in aviso:
                st.error(aviso, icon="📅")

        if primero["total_pendiente"] > 0:
            if st.button("💰 Ahorrado", type="primary", width="stretch",
                         help="Registra de una vez lo que apartaste este " + unidad):
                ahorrado(primero)
        else:
            st.success(f"Este {unidad} ya está cumplido. ¡Bien! 🎉", icon="✅")

# ---------------- Lo de más detalle, cerrado por defecto ----------------
if plan["periodos"]:
    with st.expander(f"📅 Ver el plan {unidad} a {unidad}"):
        secciones_plan.mes_a_mes(espacio, plan, objetivos)
