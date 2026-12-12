"""Punto de entrada del frontend.

Ejecutar desde mi_proyecto (con el backend ya corriendo en otra terminal):
    streamlit run app.py

Streamlit vuelve a ejecutar ESTE archivo completo cada vez que la persona toca
algo (un botón, un campo). Lo que debe sobrevivir entre ejecuciones (el token,
el espacio elegido) se guarda en st.session_state, que es un diccionario.
"""

import streamlit as st

from frontend import api
from frontend.comun import mostrar_aviso_pendiente

st.set_page_config(page_title="Alcancía · planifica tus ahorros", page_icon="🐷", layout="wide")

with open("frontend/estilos.css", encoding="utf-8") as archivo:
    st.markdown(f"<style>{archivo.read()}</style>", unsafe_allow_html=True)

mostrar_aviso_pendiente()

# ---------------- Sin sesión: solo la página de ingreso ----------------
if "token" not in st.session_state:
    st.navigation([st.Page("frontend/paginas/ingreso.py", title="Ingresar", icon="🔑")],
                  position="hidden").run()
    st.stop()


# ---------------- Con sesión: elegir espacio y navegar ----------------
def elegir_espacio() -> None:
    try:
        espacios = api.get("/api/espacios")
    except api.ErrorAPI as e:
        st.error(e.mensaje)
        if "token" not in st.session_state:  # la sesión expiró
            st.button("Ir al ingreso")
        st.stop()

    por_id = {e["id"]: e for e in espacios}
    elegido = st.session_state.get("espacio_id")
    if elegido not in por_id:
        elegido = espacios[0]["id"]

    def etiqueta(id_: int) -> str:
        e = por_id[id_]
        if e["tipo"] == "individual":
            return f"🙋 {e['nombre']}"
        return f"👥 {e['nombre']} · {e['integrantes']}"

    with st.sidebar:
        st.markdown(f"### 🐷 Alcancía\nHola, **{st.session_state['usuario']['nombre']}**")
        espacio_id = st.selectbox("Espacio", list(por_id), index=list(por_id).index(elegido),
                                  format_func=etiqueta)
    st.session_state["espacio_id"] = espacio_id
    st.session_state["espacio"] = por_id[espacio_id]


elegir_espacio()

paginas = {
    "Mis ahorros": [
        st.Page("frontend/paginas/inicio.py", title="Resumen", icon="🏠", default=True),
        st.Page("frontend/paginas/propositos.py", title="Propósitos", icon="🎯"),
        st.Page("frontend/paginas/plan.py", title="Plan y simulador", icon="🗓️"),
    ],
    "Análisis": [
        st.Page("frontend/paginas/estadisticas.py", title="Estadísticas", icon="📊"),
        st.Page("frontend/paginas/presupuestos.py", title="Presupuestos", icon="🧾"),
    ],
    "Cuenta": [
        st.Page("frontend/paginas/espacios.py", title="Espacios compartidos", icon="👥"),
        st.Page("frontend/paginas/cuenta.py", title="Mi cuenta", icon="⚙️"),
    ],
}
st.navigation(paginas).run()
