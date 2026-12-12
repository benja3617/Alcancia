# Cómo publicar Alcancía en internet

El proyecto tiene **dos partes** que se publican por separado:

| Parte | Qué es | Dónde (gratis) |
|---|---|---|
| Backend | Flask + la base de datos SQLite | **PythonAnywhere** |
| Frontend | Streamlit | **Streamlit Community Cloud** |

El código ya está preparado. Lo que falta son pasos **que haces tú**, porque requieren
crear cuentas con tus datos y aceptar sus términos.

## ¿Por qué no PostgreSQL?

El plan original decía "PostgreSQL al publicar". Lo cambiamos: **PythonAnywhere guarda
archivos de forma permanente**, así que SQLite sirve tal cual. Además, otros servicios
gratuitos (como Render) borran los archivos en cada reinicio y obligarían a reescribir
toda la capa de base de datos. Para una app de uso personal o de un grupo chico, SQLite
alcanza de sobra. Si algún día crece mucho, el cambio se hace solo en `backend/db.py`.

---

## Paso 0: subir el código a GitHub

1. Crea una cuenta en github.com, si no tienes.
2. Crea un repositorio **vacío** llamado `alcancia` (sin README).
3. En la terminal, dentro de `mi_proyecto`:

```powershell
git remote add origin https://github.com/TU_USUARIO/alcancia.git
```
```powershell
git push -u origin main
```

`.gitignore` ya excluye `.venv/`, las bases de datos `*.db` y `.streamlit/secrets.toml`,
así que **tus datos locales no se suben**.

## Paso 1: el backend en PythonAnywhere

1. Crea una cuenta gratuita en pythonanywhere.com. Tu dirección será
   `https://TU_USUARIO.pythonanywhere.com`.
2. Abre una consola **Bash** (pestaña *Consoles*) y ejecuta:
   ```bash
   git clone https://github.com/TU_USUARIO/alcancia.git
   cd alcancia
   python3.12 -m venv .venv
   .venv/bin/pip install -r requirements-backend.txt
   ```
3. Pestaña *Web* → **Add a new web app** → *Manual configuration* → Python 3.12.
4. En esa misma página:
   - **Virtualenv**: `/home/TU_USUARIO/alcancia/.venv`
   - **WSGI configuration file**: ábrelo, borra todo y deja solo:
     ```python
     import os, sys
     sys.path.insert(0, "/home/TU_USUARIO/alcancia")
     os.environ["AHORROS_DB"] = "/home/TU_USUARIO/alcancia_datos.db"
     from wsgi import app as application
     ```
     La base de datos queda **fuera** de la carpeta del código, así un `git pull`
     nunca la toca.
5. Botón verde **Reload**. Prueba en el navegador:
   `https://TU_USUARIO.pythonanywhere.com/api/salud` → debe decir `{"estado":"ok"}`.

**Para actualizar** después de cambiar el código:
```bash
cd ~/alcancia && git pull
```
y luego **Reload** en la pestaña *Web*.

## Paso 2: el frontend en Streamlit Community Cloud

1. Entra a share.streamlit.io con tu cuenta de GitHub.
2. **Create app** → elige el repositorio `alcancia`, rama `main`, archivo `app.py`.
3. En **Advanced settings → Secrets** escribe:
   ```toml
   API_URL = "https://TU_USUARIO.pythonanywhere.com"
   ```
4. **Deploy**. En un par de minutos tendrás una dirección como
   `https://alcancia-TU_USUARIO.streamlit.app`.

Streamlit Cloud instala `requirements.txt` (el frontend no necesita Flask, pero
no molesta).

## Paso 3: probar

1. Abre la dirección de Streamlit, crea una cuenta y un propósito.
2. Si dice *"No se pudo conectar con el servidor"*: revisa que `API_URL` no termine
   en `/` y que `/api/salud` responda.

## Cosas a tener en cuenta

- **El plan gratuito de PythonAnywhere** pide entrar una vez cada 3 meses y hacer clic
  en *"Run until 3 months from today"*, o la app se pausa.
- **Respaldos**: descarga de vez en cuando `alcancia_datos.db` desde la pestaña *Files*.
- **Sesión**: si recargas la página (F5) en Streamlit, se vuelve a pedir el ingreso. El
  token vive en la memoria de la pestaña y no se guarda en el navegador, a propósito:
  así nadie lo puede robar desde otra página.
- **HTTPS**: ambos servicios usan https, así que las contraseñas viajan cifradas.
