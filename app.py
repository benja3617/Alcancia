"""Punto de entrada del frontend.

Ejecutar desde mi_proyecto (con el backend ya corriendo en otra terminal):
    streamlit run app.py

Streamlit vuelve a ejecutar ESTE archivo completo cada vez que la persona toca
algo (un botón, un campo). Lo que debe sobrevivir entre ejecuciones (el token,
tu espacio) se guarda en st.session_state, que es un diccionario.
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


# ---------------- Con sesión: cargar el espacio personal y navegar ----------------
def cargar_espacio() -> None:
    try:
        espacios = api.get("/api/espacios")  # una lista con el espacio personal
    except api.ErrorAPI as e:
        st.error(e.mensaje)
        if "token" not in st.session_state:  # la sesión expiró
            st.button("Ir al ingreso")
        st.stop()
    st.session_state["espacio"] = espacios[0]
    st.session_state["espacio_id"] = espacios[0]["id"]
    with st.sidebar:
        st.markdown(f"### 🐷 Alcancía\nHola, **{st.session_state['usuario']['nombre']}**")


cargar_espacio()

paginas = [
    st.Page("frontend/paginas/inicio.py", title="Inicio", icon="🏠", default=True),
    st.Page("frontend/paginas/propositos.py", title="Propósitos", icon="🎯"),
    st.Page("frontend/paginas/analisis.py", title="Análisis", icon="📊"),
    st.Page("frontend/paginas/cuenta.py", title="Cuenta", icon="⚙️"),
]
st.navigation(paginas).run()
