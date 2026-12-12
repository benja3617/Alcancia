"""Resumen: cuánto llevas, qué apartar este período y cómo va cada propósito."""

import streamlit as st

from frontend import api
from frontend.comun import FRECUENCIA, dinero, espacio_actual, fecha_corta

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
    st.stop()

unidad = FRECUENCIA[plan["frecuencia"]]
primero = plan["periodos"][0] if plan["periodos"] else None

# ---------------- Cifras principales ----------------
ahorrado = sum(o["saldo"] for o in objetivos)
meta = sum(o["monto_meta"] for o in objetivos)
c1, c2, c3, c4 = st.columns(4)
c1.metric("Llevas juntado", dinero(ahorrado), border=True)
c2.metric("Te falta", dinero(meta - ahorrado), border=True)
c3.metric(f"Apartar este {unidad}", dinero(primero["total_asignado"]) if primero else dinero(0), border=True,
          help="Lo que el plan reparte en el período actual según tu capacidad y tus prioridades.")
atrasados = [r for r in plan["resumen"] if r["cumple_plazo"] is False]
c4.metric("Propósitos atrasados", len(atrasados), border=True)

if plan["capacidad"] is None:
    st.warning(f"Aún no dices cuánto puedes apartar por {unidad}. El plan muestra lo que "
               f"**haría falta**: {dinero(plan['necesario_primer_periodo'])} este {unidad}.", icon="💡")
elif plan["alcanza"] is False:
    st.warning(f"Para tener todo al día este {unidad} harían falta "
               f"{dinero(plan['necesario_primer_periodo'])} y puedes {dinero(plan['capacidad'])}. "
               "Se reparte según tus prioridades.", icon="⚖️")

izquierda, derecha = st.columns([1.1, 1], gap="large")

# ---------------- Qué hacer este período ----------------
with izquierda:
    st.subheader(f"Este {unidad}")
    if primero is None:
        st.success("¡Todo está completo! 🎉")
    else:
        st.caption(f"Del {fecha_corta(primero['inicio'])} al {fecha_corta(primero['fin'])}")
        iconos = {o["id"]: o["icono"] or "🎯" for o in objetivos}
        con_plazo = {r["id"] for r in plan["resumen"] if r["fecha_limite"]}
        for a in primero["asignaciones"]:
            # Un ahorro sin fecha no puede ir "atrasado": recibe lo que sobra
            falta = a["pedido"] - a["asignado"] if a["id"] in con_plazo else 0
            with st.container(border=True):
                col_a, col_b = st.columns([3, 2])
                col_a.markdown(f"{iconos.get(a['id'], '🎯')} **{a['nombre']}**")
                col_b.markdown(f"<div class='monto'>{dinero(a['asignado'])}</div>", unsafe_allow_html=True)
                if falta > 0:
                    st.caption(f"⚠️ Necesitaba {dinero(a['pedido'])} para ir al día: faltan {dinero(falta)}")
        if primero["sobrante"]:
            st.caption(f"💚 Te sobran {dinero(primero['sobrante'])} este {unidad}: quedan libres.")
        for aviso in primero["avisos"]:
            if "cuota" in aviso:
                st.error(aviso, icon="📅")

# ---------------- Cómo va cada propósito ----------------
with derecha:
    st.subheader("Tus propósitos")
    resumen = {r["id"]: r for r in plan["resumen"]}
    for o in objetivos:
        r = resumen.get(o["id"], {})
        with st.container(border=True):
            st.markdown(f"{o['icono'] or '🎯'} **{o['nombre']}** · prioridad {o['prioridad']}")
            st.progress(o["porcentaje"] / 100,
                        text=f"{dinero(o['saldo'])} de {dinero(o['monto_meta'])} ({o['porcentaje']}%)")
            if r.get("cumple_plazo") is True:
                st.caption(f"✅ Llega a tiempo · estimado {fecha_corta(r['fecha_estimada'])}")
            elif r.get("cumple_plazo") is False:
                estimado = fecha_corta(r["fecha_estimada"]) if r.get("fecha_estimada") else "no alcanza"
                st.caption(f"⚠️ Atrasado · límite {fecha_corta(r['fecha_limite'])}, estimado {estimado}")
            elif r.get("fecha_estimada"):
                st.caption(f"Sin fecha límite · estimado {fecha_corta(r['fecha_estimada'])}")
            else:
                st.caption("Sin fecha límite · recibe lo que sobre")
