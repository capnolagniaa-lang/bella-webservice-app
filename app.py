import functools
import hashlib
import hmac
import html
import inspect
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st
from streamlit_calendar import calendar

import db

st.set_page_config(page_title="Bella · Gestión", page_icon="✨", layout="wide")

TZ = ZoneInfo("America/Argentina/Buenos_Aires")
ss = st.session_state
# Al cerrar un diálogo con la X se recarga la página para que el calendario quede listo para otro clic.
DIALOGO_KW = {"on_dismiss": "rerun"} if "on_dismiss" in inspect.signature(st.dialog).parameters else {}

ESTADOS = {
    "reservado": ("Reservado", "#5B7FE8"),
    "confirmado": ("Confirmado", "#1F9D6B"),
    "completado": ("Completado", "#8A63C9"),
    "ausente": ("Ausente", "#D9534F"),
    "cancelado": ("Cancelado", "#A3A3A3"),
}
OCUPAN_AGENDA = ("reservado", "confirmado", "completado")
PENDIENTES = ("reservado", "confirmado")
SENA_ESTADOS = {
    "senado": ("Señado", "#1F9D6B", "💰"),
    "parcial": ("Seña parcial", "#E39B2D", "🟠"),
    "sin_sena": ("Sin seña", "#D9534F", "⚠️"),
}
MEDIOS_PAGO = ["Transferencia", "Mercado Pago", "Efectivo", "Tarjeta"]
ORIGENES = ["Instagram", "Facebook", "TikTok", "Google", "Recomendación", "Pasó por el local", "Otro"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]

CONFIG_DEFAULT = {
    "negocio": "Bella",
    "link_resena": "",
    "clave_hash": "",
    "sena_porcentaje": "50",
    "datos_pago": "",
    "whatsapp_modo": "auto",
    "tpl_sena": (
        "¡Hola {nombre}! 💖 Para confirmar tu turno en {negocio} del {fecha} a las {hora} hs ({servicios}) "
        "te pedimos una seña de {sena}. {datos_pago} Cuando la envíes, mandanos el comprobante por acá 🙌"
    ),
    "tpl_recordatorio": (
        "¡Hola {nombre}! 💖 Te recordamos tu turno en {negocio} el {fecha} a las {hora} hs "
        "para {servicios}. ¿Nos confirmás? Si no podés venir avisanos así lo reprogramamos 🙌"
    ),
    "tpl_reactivacion": (
        "¡Hola {nombre}! ✨ Hace un tiempito que no te vemos por {negocio} y te extrañamos. "
        "Esta semana tenemos turnos disponibles, ¿te reservamos uno? 💅"
    ),
    "tpl_cumpleanos": (
        "¡Feliz cumpleaños, {nombre}! 🎂 En {negocio} queremos festejarte con un 10% OFF "
        "en tu próximo tratamiento durante este mes. ¡Te esperamos!"
    ),
    "tpl_segunda_visita": (
        "¡Hola {nombre}! Gracias por elegir {negocio} 💖 Para mantener los resultados de tu "
        "{servicios} te recomendamos volver en unas semanas. ¿Te reservamos un turno?"
    ),
    "tpl_resena": (
        "¡Hola {nombre}! Gracias por visitarnos hoy en {negocio} 💖 Si te gustó la atención, "
        "¿nos dejarías una reseña? Nos ayuda muchísimo 🙏 {link_resena}"
    ),
}
PLANTILLAS = {
    "tpl_recordatorio": "Recordatorio de turno",
    "tpl_sena": "Pedido de seña",
    "tpl_reactivacion": "Reactivación (clientes que no vuelven)",
    "tpl_cumpleanos": "Cumpleaños",
    "tpl_segunda_visita": "Segunda visita",
    "tpl_resena": "Pedido de reseña",
}

st.markdown(
    """
    <style>
    [data-testid="stMetric"] {background: rgba(214,69,122,.06); border: 1px solid rgba(214,69,122,.18);
        border-radius: 14px; padding: 14px 16px;}
    .chip {display:inline-block; padding:2px 10px; border-radius:999px; color:#fff; font-size:.8rem;
        font-weight:600; margin-right:6px;}
    .muted {opacity:.7; font-size:.9rem;}
    a.wa-btn {display:block; text-align:center; padding:.42rem .6rem; border:1px solid rgba(49,51,63,.2);
        border-radius:.5rem; text-decoration:none !important; color:inherit !important; font-size:.92rem;
        background:transparent; line-height:1.4; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}
    a.wa-btn:hover {border-color:#25D366; color:#128C7E !important;}
    </style>
    """,
    unsafe_allow_html=True,
)

CALENDAR_CSS = """
.fc { font-family: inherit; }
.fc-event { cursor: pointer; border-radius: 6px; padding: 1px 3px; font-size: .82rem; }
.fc-toolbar-title { font-size: 1.15rem !important; text-transform: capitalize; }
.fc-col-header-cell-cushion { text-transform: capitalize; }
.fc .fc-button-primary { background: #D6457A; border-color: #D6457A; }
.fc .fc-button-primary:not(:disabled).fc-button-active,
.fc .fc-button-primary:not(:disabled):active { background: #A8305C; border-color: #A8305C; }
.fc .fc-timegrid-now-indicator-line { border-color: #D6457A; }
.fc-event.sin-sena { border-width: 2px; border-style: dashed; }

/* Vista previa al pasar el mouse: el título trae varias líneas con el detalle del turno.
   En reposo se ve lo que entra en el bloque; con el mouse encima la tarjeta crece y queda al frente. */
.fc-event-title { white-space: pre-line; line-height: 1.25; }
.fc-timegrid-event .fc-event-main, .fc-timegrid-event .fc-event-title-container { overflow: hidden; }
.fc-timegrid-event-harness:hover { z-index: 60 !important; }
/* Cada día es una capa propia: el día con el mouse encima pasa al frente para que la tarjeta tape a sus vecinos. */
.fc-timegrid-col:hover .fc-timegrid-col-events { z-index: 6; }
.fc-timegrid-event-harness:hover > .fc-timegrid-event {
    bottom: auto !important; right: auto !important; height: auto !important;
    min-height: 100%; min-width: 100%; width: max-content; max-width: 280px;
    box-shadow: 0 8px 22px rgba(0, 0, 0, .28); padding: 4px 6px;
}
.fc-timegrid-event-harness:hover .fc-event-main,
.fc-timegrid-event-harness:hover .fc-event-title-container { overflow: visible; }
/* Vista mensual: una sola línea; con el mouse encima se despliega el detalle. */
.fc-daygrid-event .fc-event-title { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.fc-daygrid-event-harness:hover { z-index: 60; position: relative; }
.fc-daygrid-event:hover {
    white-space: normal; box-shadow: 0 8px 22px rgba(0, 0, 0, .28);
    min-width: 230px; max-width: 280px; position: relative; z-index: 60;
}
.fc-daygrid-event:hover .fc-event-title { white-space: pre-line; overflow: visible; }
.fc-daygrid-dot-event:hover { background: #fff; color: #2B1F26; }
"""


# --------------------------------------------------------------------------- utilidades

def ahora():
    return datetime.now(TZ).replace(tzinfo=None, microsecond=0)


def naive(dt):
    """Fecha 'de pared' sin zona horaria (las columnas pueden ser timestamp o timestamptz)."""
    if dt is None or pd.isna(dt):
        return None
    if isinstance(dt, pd.Timestamp):
        dt = dt.to_pydatetime()
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def parse_iso(value):
    """Fechas que devuelve el calendario (configurado en UTC = hora de pared)."""
    return naive(datetime.fromisoformat(value.replace("Z", "+00:00")))


def proximo_horario():
    t = ahora() + timedelta(minutes=30)
    t = t.replace(minute=0 if t.minute < 30 else 30, second=0)
    if t.hour >= 20:
        t = (t + timedelta(days=1)).replace(hour=10, minute=0)
    elif t.hour < 9:
        t = t.replace(hour=10, minute=0)
    return t


def money(value):
    return "$" + f"{float(value or 0):,.0f}".replace(",", ".")


def fecha_larga(dt):
    return f"{DIAS[dt.weekday()]} {dt.day} de {MESES[dt.month - 1]}"


def chip(estado):
    label, color = ESTADOS.get(estado, (estado, "#777"))
    return f'<span class="chip" style="background:{color}">{label}</span>'


def telefono_wa(telefono):
    digits = re.sub(r"\D", "", str(telefono or ""))
    if digits.startswith("00"):
        digits = digits[2:]
    if not digits:
        return None
    if not digits.startswith("54"):
        digits = digits.lstrip("0")
        digits = ("549" if len(digits) == 10 else "54") + digits
    return digits


MODOS_WHATSAPP = {
    "app": "App de WhatsApp instalada en la PC o el celular (recomendado: no abre pestañas)",
    "web": "WhatsApp Web (abre una pestaña nueva por cada mensaje)",
    "auto": "Automático, wa.me (en el celular abre la app; en la PC pasa por una página intermedia)",
}


def link_wa(telefono, texto):
    numero = telefono_wa(telefono)
    if not numero:
        return None
    modo = q_config().get("whatsapp_modo")
    if modo == "app":
        return f"whatsapp://send?phone={numero}&text={quote(texto)}"
    if modo == "web":
        return f"https://web.whatsapp.com/send?phone={numero}&text={quote(texto)}"
    return f"https://wa.me/{numero}?text={quote(texto)}"


def boton_wa(destino, etiqueta, url, ayuda="Abrir el chat en WhatsApp con el mensaje listo"):
    """Botón de WhatsApp. El link de la app (whatsapp://) se abre sin crear una pestaña vacía."""
    destino_link = "_self" if url.startswith("whatsapp:") else "_blank"
    destino.markdown(f'<a class="wa-btn" href="{html.escape(url)}" target="{destino_link}" rel="noopener" '
                     f'title="{html.escape(ayuda)}">{html.escape(etiqueta)}</a>', unsafe_allow_html=True)


class _SafeDict(dict):
    def __missing__(self, key):
        return ""


def mensaje(clave, **datos):
    cfg = q_config()
    datos.setdefault("negocio", cfg["negocio"])
    datos.setdefault("link_resena", cfg["link_resena"])
    datos.setdefault("datos_pago", cfg["datos_pago"])
    return re.sub(r" {2,}", " ", cfg[clave].format_map(_SafeDict(datos))).strip()


def datos_turno_msg(t):
    ini = naive(t["inicio"])
    servicios = t.get("servicios")
    pendiente = sena_requerida(t.get("total")) - float(t.get("sena_monto") or 0)
    return dict(nombre=t["nombre"], fecha=fecha_larga(ini), hora=ini.strftime("%H:%M"),
                servicios=servicios if isinstance(servicios, str) and servicios else "tu tratamiento",
                sena=money(max(0, pendiente)))


# --------------------------------------------------------------------------- seña

def porcentaje_sena():
    try:
        return max(0.0, min(100.0, float(q_config()["sena_porcentaje"])))
    except (TypeError, ValueError):
        return 50.0


def sena_requerida(total):
    return round(float(total or 0) * porcentaje_sena() / 100)


def estado_sena(total, pagado):
    pagado = float(pagado or 0)
    if porcentaje_sena() == 0 or (pagado > 0 and pagado >= sena_requerida(total)):
        return "senado"
    return "parcial" if pagado > 0 else "sin_sena"


def chip_sena(total, pagado):
    label, color, icono = SENA_ESTADOS[estado_sena(total, pagado)]
    return f'<span class="chip" style="background:{color}">{icono} {label}</span>'


USO_SALDO = "Saldo a favor"


def saldo_actual(cur, cliente_id):
    cur.execute("SELECT COALESCE(SUM(monto), 0) AS saldo FROM movimientos_saldo WHERE cliente_id = %s", (cliente_id,))
    return float(cur.fetchone()["saldo"])


def mover_saldo(cur, cliente_id, monto, tipo, concepto, turno_id=None):
    cur.execute("INSERT INTO movimientos_saldo (cliente_id, turno_id, fecha, monto, tipo, concepto) "
                "VALUES (%s, %s, %s, %s, %s, %s)", (cliente_id, turno_id, ahora(), round(monto, 2), tipo, concepto))


TIPOS_PAGO = {
    "sena": "Seña",
    "pago_turno": "Pago del turno",
    "saldo_a_favor": "A saldo a favor",
}


def fecha_de_cobro(inicio_turno):
    """Un cobro registrado hoy de un turno de días anteriores se fecha el día del turno."""
    inicio = naive(inicio_turno)
    return inicio if inicio.date() < ahora().date() else ahora()


def registrar_cobro(cur, fecha, cliente_id, turno_id, monto, medio, tipo, concepto=None):
    cur.execute("INSERT INTO pagos (fecha, cliente_id, turno_id, monto, medio, tipo, concepto) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (fecha, cliente_id, turno_id, round(monto, 2), medio, tipo, concepto))


def aplicar_pago_sena(cur, turno_id, monto, medio, tipo="sena", fecha=None):
    """Suma un pago a la seña dentro de una transacción y lo registra en `pagos`.

    Lo que supera el precio del turno queda como saldo a favor del cliente. Si el pago se hace con saldo a
    favor, se descuenta del saldo (nunca más de lo que falta pagar del turno ni del saldo disponible).
    Si con el pago el turno queda señado, un turno reservado pasa a confirmado.
    Devuelve (aplicado al turno, excedente a saldo).
    """
    cur.execute("SELECT cliente_id, total, sena_monto, estado, fecha_inicio FROM turnos WHERE id = %s FOR UPDATE",
                (turno_id,))
    t = cur.fetchone()
    fecha = fecha or ahora()
    total, pagado = float(t["total"] or 0), float(t["sena_monto"] or 0)
    falta_turno = max(0.0, total - pagado)
    if medio == USO_SALDO:
        monto = min(monto, falta_turno, max(0.0, saldo_actual(cur, t["cliente_id"])))
    al_turno = min(monto, falta_turno)
    excedente = round(monto - al_turno, 2)
    cuando = f"{naive(t['fecha_inicio']):%d/%m}"
    if al_turno > 0:
        cur.execute(
            """UPDATE turnos SET sena_monto = COALESCE(sena_monto, 0) + %s, sena_fecha = %s,
                      sena_medio = CASE WHEN sena_medio IS NULL OR sena_medio = %s THEN %s
                                        ELSE sena_medio || ' + ' || %s END
               WHERE id = %s""",
            (al_turno, fecha, medio, medio, medio, turno_id),
        )
        registrar_cobro(cur, fecha, t["cliente_id"], turno_id, al_turno, medio, tipo)
        if medio == USO_SALDO:
            mover_saldo(cur, t["cliente_id"], -al_turno, "uso_sena", f"Usado como seña del turno del {cuando}", turno_id)
    if excedente > 0:
        mover_saldo(cur, t["cliente_id"], excedente, "excedente_sena",
                    f"Excedente de seña del turno del {cuando} ({medio})", turno_id)
        registrar_cobro(cur, fecha, t["cliente_id"], turno_id, excedente, medio, "saldo_a_favor")
    if t["estado"] == "reservado" and estado_sena(total, pagado + al_turno) == "senado":
        cur.execute("UPDATE turnos SET estado = 'confirmado' WHERE id = %s", (turno_id,))
    return al_turno, excedente


def registrar_sena(turno_id, monto, medio, tipo="sena", fecha=None):
    with db.transaction() as cur:
        return aplicar_pago_sena(cur, turno_id, monto, medio, tipo, fecha)


def texto_pago(al_turno, excedente):
    partes = []
    if al_turno:
        partes.append(f"{money(al_turno)} a la seña")
    if excedente:
        partes.append(f"{money(excedente)} a saldo a favor")
    return " y ".join(partes) or "sin cambios"


def hash_clave(clave, sal=None):
    sal = sal or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", clave.encode(), bytes.fromhex(sal), 200_000).hex()
    return f"{sal}${digest}"


def clave_valida(clave, guardado):
    try:
        sal, _ = guardado.split("$", 1)
    except ValueError:
        return False
    return hmac.compare_digest(hash_clave(clave, sal), guardado)


def flash(texto, icono="✅"):
    ss.setdefault("flash", []).append((texto, icono))


def invalidar():
    st.cache_data.clear()
    ss.cal_key = ss.get("cal_key", 0) + 1


def abrir_dialogo(tipo, **kwargs):
    ss.dialogo = (tipo, kwargs)


def ir_a(pagina, cliente_id=None):
    ss.goto = (pagina, cliente_id)


def seguro(fn):
    """Muestra los errores de base de datos en pantalla en lugar de romper la página."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except db.DBError as e:
            st.error(f"⚠️ {e}")
    return wrapper


# --------------------------------------------------------------------------- lecturas

@st.cache_data(ttl=300, show_spinner=False)
def q_config():
    cfg = dict(CONFIG_DEFAULT)
    cfg.update({r["clave"]: r["valor"] for r in db.fetch("SELECT clave, valor FROM configuracion")})
    return cfg


@st.cache_data(ttl=120, show_spinner=False)
def q_clientes():
    return db.fetch(
        """SELECT id, nombre, apellido, edad, telefono, email, fecha_nacimiento, origen,
                  acepta_mensajes, creado_en, domicilio
           FROM clientes ORDER BY apellido, nombre"""
    )


@st.cache_data(ttl=300, show_spinner=False)
def q_tratamientos():
    rows = db.fetch(
        "SELECT id, nombre, precio, duracion_min, activo, descripcion FROM tratamientos ORDER BY nombre"
    )
    for r in rows:
        r["precio"] = float(r["precio"] or 0)
    return rows


def aplicar_descuento(precio_lista, porcentaje):
    """Precio final con el porcentaje que elige quien carga el turno."""
    return float(precio_lista or 0) - round(float(precio_lista or 0) * float(porcentaje or 0) / 100)


def datos_descuento(precio_lista, total):
    """(porcentaje, monto) efectivamente descontados; (None, None) si no hay descuento."""
    lista = float(precio_lista or 0)
    rebaja = round(max(0.0, lista - float(total or 0)))
    if not rebaja or not lista:
        return None, None
    return round(rebaja / lista * 100, 2), float(rebaja)


@st.cache_data(ttl=60, show_spinner=False)
def q_saldos():
    """{cliente_id: saldo a favor} solo de clientes con saldo distinto de cero."""
    return {r["cliente_id"]: float(r["saldo"]) for r in db.fetch(
        "SELECT cliente_id, SUM(monto) AS saldo FROM movimientos_saldo GROUP BY cliente_id HAVING SUM(monto) <> 0")}


def saldo_cliente(cliente_id):
    return q_saldos().get(int(cliente_id), 0.0) if cliente_id else 0.0


@st.cache_data(ttl=300, show_spinner=False)
def q_gastos():
    rows = db.fetch("SELECT id, concepto, monto, activo, notas FROM gastos_fijos ORDER BY monto DESC, concepto")
    for r in rows:
        r["monto"] = float(r["monto"])
    return rows


@st.cache_data(ttl=300, show_spinner=False)
def q_fechas():
    return db.fetch("SELECT id, fecha, titulo, anual, notas FROM fechas_especiales ORDER BY fecha")


@st.cache_data(ttl=300, show_spinner=False)
def q_profesionales():
    return db.fetch("SELECT id, nombre, activo FROM profesionales ORDER BY nombre")


PALETA_PROFESIONALES = ["#D6457A", "#5B7FE8", "#1F9D6B", "#E39B2D", "#8A63C9", "#2AA5B8", "#C2563A", "#6B7A8F"]
SIN_ASIGNAR = "Sin asignar"


def color_profesional(profesional_id):
    ids = [p["id"] for p in q_profesionales()]
    if profesional_id in ids:
        return PALETA_PROFESIONALES[ids.index(profesional_id) % len(PALETA_PROFESIONALES)]
    return "#9A9A9A"


def nombre_profesional(profesional_id):
    return next((p["nombre"] for p in q_profesionales() if p["id"] == profesional_id), SIN_ASIGNAR)


def elegir_profesional(columna, etiqueta, actual=None, key=None):
    """Selector de profesional. Devuelve (id, nombre); (None, None) si no hay profesionales cargadas."""
    activas = [p["id"] for p in q_profesionales() if p["activo"]]
    opciones = activas + ([actual] if actual and actual not in activas else [])
    if not opciones:
        columna.caption("👤 Sin profesionales cargadas (💄 Tratamientos → 👩‍⚕️ Profesionales).")
        return None, None
    elegido = columna.selectbox(etiqueta, opciones, index=opciones.index(actual) if actual in opciones else None,
                                format_func=nombre_profesional, placeholder="Elegí profesional", key=key)
    return elegido, (nombre_profesional(elegido) if elegido else None)


TURNO_COLS = ["id", "cliente_id", "inicio", "fin", "servicios", "profesional", "profesional_id", "estado", "notas",
              "total", "precio_lista", "descuento_porcentaje", "descuento_monto",
              "sena_monto", "sena_fecha", "sena_medio", "nombre", "apellido", "telefono", "acepta_mensajes"]


@st.cache_data(ttl=60, show_spinner=False)
def q_turnos():
    rows = db.fetch(
        """SELECT t.id, t.cliente_id, t.fecha_inicio AS inicio, t.fecha_fin AS fin, t.servicios,
                  COALESCE(p.nombre, t.profesional) AS profesional, t.profesional_id, t.estado, t.notas,
                  t.total, t.precio_lista, t.descuento_porcentaje, t.descuento_monto,
                  t.sena_monto, t.sena_fecha, t.sena_medio,
                  c.nombre, c.apellido, c.telefono, c.acepta_mensajes
           FROM turnos t JOIN clientes c ON c.id = t.cliente_id
           LEFT JOIN profesionales p ON p.id = t.profesional_id
           ORDER BY t.fecha_inicio"""
    )
    for r in rows:
        r["inicio"] = naive(r["inicio"])
        r["fin"] = naive(r["fin"]) or r["inicio"] + timedelta(hours=1)
        r["total"] = float(r["total"] or 0)
        r["precio_lista"] = float(r["precio_lista"]) if r["precio_lista"] is not None else r["total"]
        r["descuento_monto"] = float(r["descuento_monto"] or 0)
        r["descuento_porcentaje"] = float(r["descuento_porcentaje"] or 0)
        r["sena_monto"] = float(r["sena_monto"] or 0)
        r["sena_fecha"] = naive(r["sena_fecha"])
    return rows


def df_turnos():
    df = pd.DataFrame(q_turnos(), columns=TURNO_COLS)
    df["inicio"] = pd.to_datetime(df["inicio"])
    df["fin"] = pd.to_datetime(df["fin"])
    df["total"] = df["total"].astype(float)
    df["sena_monto"] = df["sena_monto"].astype(float)
    df["sena"] = [estado_sena(total, pagado) for total, pagado in zip(df["total"], df["sena_monto"])]
    df["falta_sena"] = df["estado"].isin(PENDIENTES) & (df["sena"] != "senado")
    df["cliente"] = df["nombre"].fillna("") + " " + df["apellido"].fillna("")
    return df


def df_clientes():
    cl = pd.DataFrame(q_clientes(), columns=["id", "nombre", "apellido", "edad", "telefono", "email",
                                             "fecha_nacimiento", "origen", "acepta_mensajes", "creado_en",
                                             "domicilio"])
    t = df_turnos()
    now = pd.Timestamp(ahora())
    visitas = t[t["estado"].isin(OCUPAN_AGENDA) & (t["inicio"] <= now)]
    completados = t[t["estado"] == "completado"]
    futuros = t[t["estado"].isin(PENDIENTES) & (t["inicio"] > now)]

    def por_cliente(serie):
        # Se mapea con un dict: con Series vacías de fechas, pandas falla al alinear tipos.
        return cl["id"].map(serie.to_dict())

    cl["cliente"] = cl["nombre"] + " " + cl["apellido"]
    cl["visitas"] = por_cliente(visitas.groupby("cliente_id")["id"].count()).fillna(0).astype(int)
    cl["gastado"] = por_cliente(completados.groupby("cliente_id")["total"].sum()).fillna(0.0).astype(float)
    cl["ultima_visita"] = pd.to_datetime(por_cliente(visitas.groupby("cliente_id")["inicio"].max()))
    cl["proximo_turno"] = pd.to_datetime(por_cliente(futuros.groupby("cliente_id")["inicio"].min()))
    cl["ultimo_servicio"] = por_cliente(visitas.sort_values("inicio").groupby("cliente_id")["servicios"].last())
    cl["dias_sin_venir"] = (now - cl["ultima_visita"]).dt.days
    cl["fecha_nacimiento"] = pd.to_datetime(cl["fecha_nacimiento"], errors="coerce")
    cl["creado_en"] = pd.to_datetime(cl["creado_en"], errors="coerce")
    return cl


def turnos_en_horario(inicio, fin, excluir_id=None):
    """Turnos activos que se pisan con el rango, de cualquier profesional."""
    return db.fetch(
        """SELECT t.fecha_inicio, t.fecha_fin, t.profesional_id, c.nombre, c.apellido
           FROM turnos t JOIN clientes c ON c.id = t.cliente_id
           WHERE t.estado IN ('reservado', 'confirmado', 'completado')
             AND t.fecha_inicio < %s AND t.fecha_fin > %s AND t.id <> %s
           ORDER BY t.fecha_inicio""",
        (fin, inicio, excluir_id or -1),
    )


def superposiciones(inicio, fin, profesional_id, excluir_id=None):
    """Turnos que chocan con el rango para la misma profesional (o sin asignar, si no tiene)."""
    return [t for t in turnos_en_horario(inicio, fin, excluir_id) if t["profesional_id"] == profesional_id]


def profesionales_libres(inicio, fin, excluir_id=None):
    ocupadas = {t["profesional_id"] for t in turnos_en_horario(inicio, fin, excluir_id)}
    return [p["nombre"] for p in q_profesionales() if p["activo"] and p["id"] not in ocupadas]


def describir_choques(choques):
    return ", ".join(f"{c['nombre']} {c['apellido']} ({naive(c['fecha_inicio']):%H:%M}–{naive(c['fecha_fin']):%H:%M})"
                     for c in choques)


# --------------------------------------------------------------------------- escrituras

def _anotar_historia(cur, turno_id, cliente_id, inicio, servicios, profesional=None):
    """Entrada automática en la historia clínica (una sola por turno)."""
    cur.execute(
        """INSERT INTO historia_entradas (cliente_id, fecha, tipo, texto, autor, turno_id)
           VALUES (%s, %s, 'turno', %s, %s, %s) ON CONFLICT (turno_id) DO NOTHING""",
        (cliente_id, naive(inicio), f"Turno realizado: {servicios or 'sin detalle'}", profesional or None, turno_id),
    )


def cambiar_estado(ids, estado):
    """Cambia el estado; al completar un turno se deja registro en la historia clínica."""
    with db.transaction() as cur:
        cur.execute("""SELECT id, cliente_id, fecha_inicio, servicios, profesional, estado
                       FROM turnos WHERE id = ANY(%s)""", (list(ids),))
        for t in cur.fetchall():
            if estado == "completado" and t["estado"] != "completado":
                _anotar_historia(cur, t["id"], t["cliente_id"], t["fecha_inicio"], t["servicios"], t["profesional"])
        cur.execute("UPDATE turnos SET estado = %s WHERE id = ANY(%s)", (estado, list(ids)))


def alerta_antecedentes(cliente_id):
    """Muestra alergias, medicación y contraindicaciones antes de atender o agendar."""
    hc = db.fetch_one(
        "SELECT alergias, medicacion, contraindicaciones FROM historias_clinicas WHERE cliente_id = %s",
        (int(cliente_id),),
    )
    if not hc:
        return
    partes = [f"**{titulo}:** {hc[campo]}" for campo, titulo in
              (("alergias", "Alergias"), ("medicacion", "Medicación"), ("contraindicaciones", "Contraindicaciones"))
              if (hc[campo] or "").strip()]
    if partes:
        st.warning("⚕️ " + "  \n".join(partes))


def guardar_config(valores):
    with db.transaction() as cur:
        for clave, valor in valores.items():
            cur.execute(
                """INSERT INTO configuracion (clave, valor) VALUES (%s, %s)
                   ON CONFLICT (clave) DO UPDATE SET valor = EXCLUDED.valor""",
                (clave, valor),
            )


# --------------------------------------------------------------------------- diálogos

@st.dialog("Nuevo turno", width="large", **DIALOGO_KW)
@seguro
def dialogo_nuevo_turno(inicio=None, duracion=None, cliente_id=None, profesional_id=None):
    inicio = inicio or proximo_horario()
    profesional_id = profesional_id or ss.get("ultimo_profesional")
    tratamientos = [t for t in q_tratamientos() if t["activo"]]
    clientes = {c["id"]: c for c in q_clientes()}

    modo = st.radio("Cliente", ["Existente", "Nuevo"], horizontal=True,
                    index=0 if clientes else 1, label_visibility="collapsed")
    if modo == "Existente":
        ids = list(clientes)
        proximos = proximos_turnos()
        cli_id = st.selectbox(
            "Cliente", ids, index=ids.index(cliente_id) if cliente_id in clientes else None,
            format_func=lambda i: f"{clientes[i]['nombre']} {clientes[i]['apellido']} · "
                                  f"{clientes[i]['telefono'] or 's/tel'}{etiqueta_proximo(proximos.get(i))}"
                                  f"{etiqueta_saldo(i)}",
            placeholder="Buscá por nombre, apellido o teléfono…",
        )
        if cli_id:
            alerta_antecedentes(cli_id)
            if proximos.get(cli_id):
                detalle = "  \n".join(f"• {fecha_larga(t['inicio']).capitalize()} {t['inicio']:%H:%M} — "
                                      f"{t['servicios'] or 'Turno'} con {t['profesional'] or SIN_ASIGNAR}"
                                      for t in proximos[cli_id])
                st.info(f"📅 **Ya tiene {len(proximos[cli_id])} turno(s) próximo(s):**  \n{detalle}")
        nuevo = None
    else:
        cli_id = None
        c1, c2, c3 = st.columns(3)
        nuevo = dict(nombre=c1.text_input("Nombre *").strip(), apellido=c2.text_input("Apellido *").strip(),
                     telefono=c3.text_input("WhatsApp *").strip())

    trat_ids = st.multiselect(
        "Tratamientos *", [t["id"] for t in tratamientos],
        format_func=lambda i: next(f"{t['nombre']} · {money(t['precio'])} · {t['duracion_min']} min"
                                   for t in tratamientos if t["id"] == i),
        placeholder="Elegí uno o más tratamientos",
    )
    elegidos = [t for t in tratamientos if t["id"] in trat_ids]
    duracion_sugerida = sum(t["duracion_min"] for t in elegidos) or duracion or 60
    precio_lista = sum(t["precio"] for t in elegidos)

    c1, c2, c3 = st.columns(3)
    fecha = c1.date_input("Fecha", inicio.date(), format="DD/MM/YYYY")
    hora = c2.time_input("Hora", inicio.time(), step=timedelta(minutes=15))
    minutos = c3.number_input("Duración (min)", 15, 720, min(720, int(duracion_sugerida)), step=15)
    c1, c2, c3 = st.columns(3)
    c1.markdown(f"Precio de lista  \n**{money(precio_lista)}**")
    porcentaje = c2.number_input("Descuento (%)", 0.0, 100.0, 0.0, step=5.0, format="%g")
    total = c3.number_input("Precio final ($)", 0.0, value=aplicar_descuento(precio_lista, porcentaje), step=500.0,
                            help="Se calcula con el descuento. Podés ajustarlo a mano (por ejemplo, para redondear).")
    if precio_lista and total != precio_lista:
        diferencia = precio_lista - total
        st.caption(f"Precio de lista {money(precio_lista)} "
                   + (f"− descuento {money(diferencia)}" if diferencia > 0 else f"+ recargo {money(-diferencia)}")
                   + f" = **{money(total)}**")
    c1, c2 = st.columns(2)
    estado = c1.selectbox("Estado", list(PENDIENTES), format_func=lambda e: ESTADOS[e][0])
    prof_id, prof_nombre = elegir_profesional(c2, "Profesional *", profesional_id)
    hay_profesionales = any(p["activo"] for p in q_profesionales())
    notas = st.text_area("Notas del turno", placeholder="Ej.: trae su propio esmalte, alergia a…", height=80)

    requerida = sena_requerida(total)
    with st.container(border=True):
        st.markdown(f"**💰 Seña ({porcentaje_sena():.0f}%): {money(requerida)}**")
        disponible = saldo_cliente(cli_id) if modo == "Existente" else 0.0
        usa_saldo = 0.0
        if disponible > 0:
            if st.checkbox(f"💳 Usar saldo a favor del cliente (disponible {money(disponible)})", value=True):
                usa_saldo = min(disponible, requerida)
        c1, c2, c3 = st.columns([1.2, 1, 1], vertical_alignment="bottom")
        pago_sena = c1.toggle("Ya pagó la seña" if not usa_saldo else "Además pagó")
        monto_sena, medio_sena = 0.0, None
        if pago_sena:
            monto_sena = c2.number_input("Monto pagado ($)", 0.0, value=float(max(0.0, requerida - usa_saldo)),
                                         step=500.0, help="Puede ser más que la seña: lo que supere el precio "
                                                          "del turno queda como saldo a favor del cliente.")
            medio_sena = c3.selectbox("Medio de pago", MEDIOS_PAGO)
        pagado_total = usa_saldo + monto_sena
        if usa_saldo:
            st.caption(f"💳 Se usan {money(usa_saldo)} del saldo a favor.")
        if pagado_total > total:
            st.caption(f"💳 Pagó {money(pagado_total - total)} más que el precio del turno: queda como **saldo a "
                       "favor** del cliente.")
        elif 0 < pagado_total < requerida:
            st.caption(f"🟠 Quedará como seña parcial: faltan {money(requerida - pagado_total)}.")
        elif not pagado_total:
            st.caption("⚠️ El turno quedará marcado **Sin seña** hasta que registres el pago desde el detalle del turno.")

    ini = datetime.combine(fecha, hora).replace(second=0)
    fin = ini + timedelta(minutes=int(minutos))
    st.caption(f"🕒 {fecha_larga(ini).capitalize()} de {ini:%H:%M} a {fin:%H:%M} hs")
    if ini < ahora():
        st.info("La fecha elegida ya pasó: el turno quedará cargado como histórico.")

    forzar = True
    if prof_id or not hay_profesionales:
        choques = superposiciones(ini, fin, prof_id)
        libres = profesionales_libres(ini, fin)
        if choques:
            quien = prof_nombre or "La agenda"
            st.warning(f"**{quien}** ya tiene turno en ese horario: {describir_choques(choques)}."
                       + (f"  \n✅ Libres en ese horario: **{', '.join(libres)}**." if libres else
                          "  \nNo hay otras profesionales libres en ese horario."))
            forzar = st.checkbox("Agendar igual (por ejemplo, atiende dos cabinas a la vez)")
        elif hay_profesionales:
            otros = [t for t in turnos_en_horario(ini, fin) if t["profesional_id"] != prof_id]
            if otros:
                st.caption(f"👥 En ese horario también hay {len(otros)} turno(s) con otras profesionales.")

    if st.button("Confirmar turno", type="primary", width="stretch", disabled=not forzar):
        if modo == "Existente" and not cli_id:
            st.error("Elegí un cliente.")
            return
        if hay_profesionales and not prof_id:
            st.error("Elegí la profesional que atiende el turno.")
            return
        if nuevo is not None and not all(nuevo.values()):
            st.error("Completá nombre, apellido y WhatsApp del cliente nuevo.")
            return
        if not elegidos:
            st.error("Elegí al menos un tratamiento.")
            return
        servicios = ", ".join(t["nombre"] for t in elegidos)
        desc_pct, desc_monto = datos_descuento(precio_lista, total)
        con_sena = (pago_sena and monto_sena > 0) or usa_saldo > 0
        with db.transaction() as cur:
            if nuevo is not None:
                cur.execute("INSERT INTO clientes (nombre, apellido, telefono) VALUES (%s, %s, %s) RETURNING id",
                            (nuevo["nombre"], nuevo["apellido"], nuevo["telefono"]))
                cli_id = cur.fetchone()["id"]
            cur.execute(
                """INSERT INTO turnos (cliente_id, fecha_inicio, fecha_fin, servicios, profesional, profesional_id,
                                       estado, notas, total, precio_lista, descuento_porcentaje, descuento_monto)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (cli_id, ini, fin, servicios, prof_nombre, prof_id, estado, notas or None, total,
                 precio_lista, desc_pct, desc_monto),
            )
            turno_id = cur.fetchone()["id"]
            excedente = 0.0
            if usa_saldo:
                aplicar_pago_sena(cur, turno_id, usa_saldo, USO_SALDO)
            if pago_sena and monto_sena > 0:
                excedente = aplicar_pago_sena(cur, turno_id, monto_sena, medio_sena)[1]
            for t in elegidos:
                cur.execute("INSERT INTO turno_tratamientos (turno_id, tratamiento_id, precio) VALUES (%s, %s, %s)",
                            (turno_id, t["id"], t["precio"]))
        ss.cal_fecha = ini.date().isoformat()
        ss.ultimo_profesional = prof_id
        invalidar()
        flash(f"Turno agendado: {fecha_larga(ini)} {ini:%H:%M} hs" + (f" con {prof_nombre}" if prof_nombre else ""))
        if not con_sena:
            flash(f"Recordá cobrar la seña de {money(requerida)}", "⚠️")
        if excedente:
            flash(f"{money(excedente)} quedaron como saldo a favor del cliente", "💳")
        st.rerun()


@st.dialog("Detalle del turno", width="large", **DIALOGO_KW)
@seguro
def dialogo_turno(turno_id):
    t = db.fetch_one(
        """SELECT t.id, t.cliente_id, t.fecha_inicio AS inicio, t.fecha_fin AS fin, t.servicios,
                  COALESCE(p.nombre, t.profesional) AS profesional, t.profesional_id, t.estado, t.notas,
                  t.total, t.precio_lista, t.descuento_porcentaje, t.descuento_monto,
                  t.sena_monto, t.sena_fecha, t.sena_medio, c.nombre, c.apellido, c.telefono
           FROM turnos t JOIN clientes c ON c.id = t.cliente_id
           LEFT JOIN profesionales p ON p.id = t.profesional_id WHERE t.id = %s""",
        (turno_id,),
    )
    if not t:
        st.error("Este turno ya no existe.")
        return
    ini = naive(t["inicio"])
    fin = naive(t["fin"]) or ini + timedelta(hours=1)
    # Turnos anteriores a los descuentos no tienen precio de lista: se toma el total.
    lista = float(t["precio_lista"] if t["precio_lista"] is not None else t["total"] or 0)
    pct_actual = float(t["descuento_porcentaje"] or 0)

    st.markdown(f"### {t['nombre']} {t['apellido']} {chip(t['estado'])} {chip_sena(t['total'], t['sena_monto'])}",
                unsafe_allow_html=True)
    precio = money(t["total"])
    if t["descuento_monto"]:
        precio = (f"~~{money(lista)}~~ **{money(t['total'])}** "
                  f"(🏷️ {pct_actual:g}% −{money(t['descuento_monto'])})")
    st.markdown(f"**{fecha_larga(ini).capitalize()}**, {ini:%H:%M} a {fin:%H:%M} hs · {t['servicios'] or 'Turno'}"
                f" · {precio} · 👤 {t['profesional'] or SIN_ASIGNAR}")
    alerta_antecedentes(t["cliente_id"])
    seccion_sena(t)

    c1, c2, c3, c4 = st.columns(4)
    url = link_wa(t["telefono"], mensaje("tpl_recordatorio", **datos_turno_msg(t)))
    if url:
        boton_wa(c1, "💬 Recordatorio", url)
    else:
        c1.caption("Sin teléfono cargado")
    if t["estado"] in PENDIENTES:
        resta = max(0.0, float(t["total"] or 0) - float(t["sena_monto"] or 0))
        with c2.popover("✅ Completar", width="stretch"):
            if resta > 0:
                st.markdown(f"Resta cobrar **{money(resta)}**"
                            + (f" (ya pagó {money(t['sena_monto'])})" if t["sena_monto"] else ""))
                dos_medios = st.toggle("Pagó con dos medios", key=f"dos_medios_{turno_id}",
                                       help="Por ejemplo, una parte en efectivo y otra por transferencia.")
                cobro = st.number_input("Monto cobrado ($)" if not dos_medios else "Primer pago ($)", 0.0,
                                        value=resta, step=500.0, key=f"cobro_{turno_id}",
                                        help="Si cobrás de más, el excedente queda como saldo a favor del cliente.")
                medio_cobro = st.selectbox("Medio de pago", MEDIOS_PAGO, key=f"medio_cobro_{turno_id}")
                pagos = [(cobro, medio_cobro)]
                if dos_medios:
                    cobro2 = st.number_input("Segundo pago ($)", 0.0, value=max(0.0, resta - cobro), step=500.0,
                                             help="Se completa solo con lo que falta para llegar al total.")
                    medio2 = st.selectbox("Medio del segundo pago", MEDIOS_PAGO, index=1, key=f"medio2_{turno_id}")
                    pagos.append((cobro2, medio2))
                    suma = cobro + cobro2
                    st.caption(f"Total: **{money(suma)}** de {money(resta)}"
                               + (f" · faltan {money(resta - suma)}" if suma < resta else
                                  f" · {money(suma - resta)} a saldo a favor" if suma > resta else " ✅"))
                if st.button("💵 Cobrar y completar", type="primary", key=f"cobrar_{turno_id}", width="stretch"):
                    excedente = 0.0
                    with db.transaction() as cur:
                        for monto, medio in pagos:
                            if monto > 0:
                                excedente += aplicar_pago_sena(cur, turno_id, monto, medio, "pago_turno",
                                                               fecha_de_cobro(t["inicio"]))[1]
                    cambiar_estado([turno_id], "completado")
                    invalidar()
                    detalle = " + ".join(f"{money(m)} {medio}" for m, medio in pagos if m > 0) or "sin monto"
                    flash(f"Turno completado. Cobro registrado: {detalle}"
                          + (f"; {money(excedente)} a saldo a favor" if excedente else ""), "💵")
                    st.rerun()
                if st.button("Completar sin registrar cobro", key=f"completar_sin_{turno_id}", width="stretch"):
                    cambiar_estado([turno_id], "completado")
                    invalidar()
                    flash("Turno completado (sin cobro registrado)", "✅")
                    st.rerun()
            else:
                st.caption("Ya está pago por completo.")
                if st.button("✅ Completar", type="primary", key=f"completar_{turno_id}", width="stretch"):
                    cambiar_estado([turno_id], "completado")
                    invalidar()
                    flash("Turno completado y registrado en la historia clínica")
                    st.rerun()
    if t["estado"] in PENDIENTES:
        with c3.popover("🚫 Cancelar", width="stretch"):
            motivo = st.text_input("Motivo (opcional)", key=f"motivo_cancel_{turno_id}",
                                   placeholder="Ej.: avisó que está enferma")
            a_saldo = False
            if t["sena_monto"]:
                a_saldo = st.checkbox(f"Pasar la seña ({money(t['sena_monto'])}) a saldo a favor del cliente",
                                      key=f"sena_a_saldo_{turno_id}",
                                      help="Si no lo marcás, la seña queda registrada en el turno cancelado.")
            if st.button("Confirmar cancelación", type="primary", key=f"cancelar_{turno_id}", width="stretch"):
                nota = f"[Cancelado el {ahora():%d/%m/%Y %H:%M}" + (f": {motivo.strip()}]" if motivo.strip() else "]")
                with db.transaction() as cur:
                    if a_saldo:
                        mover_saldo(cur, t["cliente_id"], float(t["sena_monto"]), "cancelacion",
                                    f"Seña del turno cancelado del {ini:%d/%m}", turno_id)
                        nota += f" [Seña de {money(t['sena_monto'])} pasada a saldo a favor]"
                        cur.execute("UPDATE turnos SET sena_monto = NULL, sena_fecha = NULL, sena_medio = NULL "
                                    "WHERE id = %s", (turno_id,))
                    cur.execute("""UPDATE turnos SET estado = 'cancelado',
                                         notas = concat_ws(E'\\n', NULLIF(notas, ''), %s) WHERE id = %s""",
                                (nota, turno_id))
                invalidar()
                flash("Turno cancelado (se oculta de la agenda; activá «Cancelados» para verlo)"
                      + (f". {money(t['sena_monto'])} pasaron a saldo a favor" if a_saldo else ""), "🚫")
                st.rerun()
    elif t["estado"] == "cancelado" and c3.button("↩️ Reactivar", width="stretch"):
        db.execute("UPDATE turnos SET estado = 'reservado' WHERE id = %s", (turno_id,))
        choques = superposiciones(ini, fin, t["profesional_id"], turno_id)
        invalidar()
        flash("Turno reactivado" + (f", pero choca con: {describir_choques(choques)}" if choques else ""),
              "⚠️" if choques else "↩️")
        st.rerun()
    if c4.button("👤 Ver ficha", width="stretch"):
        ir_a("👥 Clientes", t["cliente_id"])
        st.rerun()

    editar_turno(t, lista, pct_actual)

    with st.expander("🗑️ Eliminar turno"):
        st.caption("Si el cliente canceló, conviene marcarlo como **Cancelado** para conservar el historial.")
        pagado = db.fetch_one("SELECT COUNT(*) AS n, COALESCE(SUM(monto), 0) AS total FROM pagos WHERE turno_id = %s",
                              (turno_id,))
        borrar_pagos = True
        if pagado and pagado["n"]:
            st.warning(f"Este turno tiene **{pagado['n']} pago(s) registrados por {money(pagado['total'])}**. "
                       "Si el cliente pagó y no vino, usá **🚫 Cancelar** (la seña queda registrada o pasa a saldo "
                       "a favor). Eliminarlo solo tiene sentido si el turno y sus pagos se cargaron por error.")
            borrar_pagos = st.checkbox("Borrar también los pagos (se cargaron por error)", key=f"del_pagos_{turno_id}",
                                       help="Se borran de Facturación y se deshacen los movimientos de saldo a favor "
                                            "que generaron.")
        confirmar = st.checkbox("Sí, quiero eliminarlo definitivamente", key=f"del_{turno_id}")
        if st.button("Eliminar", disabled=not (confirmar and borrar_pagos), key=f"del_btn_{turno_id}"):
            with db.transaction() as cur:
                cur.execute("DELETE FROM pagos WHERE turno_id = %s", (turno_id,))
                cur.execute("DELETE FROM movimientos_saldo WHERE turno_id = %s "
                            "AND tipo IN ('excedente_sena', 'uso_sena')", (turno_id,))
                cur.execute("DELETE FROM turnos WHERE id = %s", (turno_id,))
            invalidar()
            flash("Turno eliminado" + (f" junto con sus pagos ({money(pagado['total'])})"
                                       if pagado and pagado["n"] else ""), "🗑️")
            st.rerun()


def editar_turno(t, lista, pct_actual):
    """Edición del turno. Sin st.form para que precio, duración y superposición se recalculen en el momento."""
    turno_id = t["id"]
    ini = naive(t["inicio"])
    fin = naive(t["fin"]) or ini + timedelta(hours=1)
    minutos_actuales = min(720, max(15, int((fin - ini).total_seconds() // 60)))
    catalogo = {x["id"]: x for x in q_tratamientos()}
    vinculados = {r["tratamiento_id"]: float(r["precio"]) if r["precio"] is not None else None
                  for r in db.fetch("SELECT tratamiento_id, precio FROM turno_tratamientos WHERE turno_id = %s",
                                    (turno_id,))}
    sueltos = []
    if not vinculados and t["servicios"]:
        # Turnos cargados antes de vincular tratamientos: se reconocen por nombre.
        por_nombre = {x["nombre"].strip().lower(): x["id"] for x in catalogo.values()}
        for nombre in re.split(r",\s*", t["servicios"]):
            if nombre.strip().lower() in por_nombre:
                vinculados[por_nombre[nombre.strip().lower()]] = None
            elif nombre.strip():
                sueltos.append(nombre.strip())
    actuales = list(vinculados)

    def precio(i):
        return vinculados[i] if vinculados.get(i) is not None else catalogo[i]["precio"]

    with st.container(border=True):
        st.markdown("**✏️ Editar turno**")
        opciones = [i for i, x in catalogo.items() if x["activo"] or i in vinculados]
        elegidos = st.multiselect(
            "Tratamientos", opciones, default=actuales, key=f"trat_turno_{turno_id}",
            format_func=lambda i: f"{catalogo[i]['nombre']} · {money(precio(i))} · {catalogo[i]['duracion_min']} min",
            placeholder="Agregá o quitá tratamientos")
        if sueltos:
            st.caption(f"Servicios cargados a mano que no están en el catálogo: {', '.join(sueltos)}. "
                       "Si cambiás los tratamientos, se reemplazan por los elegidos.")
        cambiaron = set(elegidos) != set(actuales)
        nueva_lista = float(sum(precio(i) for i in elegidos)) if cambiaron else lista
        duracion_default = (min(720, sum(catalogo[i]["duracion_min"] for i in elegidos) or minutos_actuales)
                            if cambiaron else minutos_actuales)

        c1, c2, c3 = st.columns(3)
        fecha = c1.date_input("Fecha", ini.date(), format="DD/MM/YYYY", key=f"fecha_turno_{turno_id}")
        hora = c2.time_input("Hora", ini.time(), step=timedelta(minutes=15), key=f"hora_turno_{turno_id}")
        minutos = c3.number_input("Duración (min)", 15, 720, duracion_default, step=15,
                                  help="Se ajusta sola al agregar o quitar tratamientos.")
        c1, c2 = st.columns(2)
        estados = list(ESTADOS)
        estado = c1.selectbox("Estado", estados, index=estados.index(t["estado"]) if t["estado"] in ESTADOS else 0,
                              format_func=lambda e: ESTADOS[e][0], key=f"estado_turno_{turno_id}")
        prof_id, prof_nombre = elegir_profesional(c2, "Profesional", t["profesional_id"],
                                                  key=f"prof_turno_{turno_id}")
        c1, c2, c3 = st.columns(3)
        c1.markdown(f"Precio de lista  \n**{money(nueva_lista)}**"
                    + (f" <span class='muted'>(antes {money(lista)})</span>" if nueva_lista != lista else ""),
                    unsafe_allow_html=True)
        porcentaje = c2.number_input("Descuento (%)", 0.0, 100.0, pct_actual, step=5.0, format="%g",
                                     key=f"pct_turno_{turno_id}")
        recalcular = cambiaron or porcentaje != pct_actual
        total = c3.number_input("Precio final ($)", 0.0, step=500.0,
                                value=aplicar_descuento(nueva_lista, porcentaje) if recalcular else float(t["total"] or 0),
                                help="Se recalcula al cambiar tratamientos o descuento. Podés ajustarlo a mano.")
        if total != float(t["total"] or 0):
            st.caption(f"💲 El precio pasa de {money(t['total'])} a **{money(total)}**. "
                       f"Seña requerida: {money(sena_requerida(total))}"
                       + (f" (ya pagó {money(t['sena_monto'])})" if t["sena_monto"] else "") + ".")
        notas = st.text_area("Notas", t["notas"] or "", height=80, key=f"notas_turno_{turno_id}")

        nuevo_ini = datetime.combine(fecha, hora).replace(second=0)
        nuevo_fin = nuevo_ini + timedelta(minutes=int(minutos))
        choques = superposiciones(nuevo_ini, nuevo_fin, prof_id, turno_id) if estado in OCUPAN_AGENDA else []
        if choques:
            libres = profesionales_libres(nuevo_ini, nuevo_fin, turno_id)
            st.warning(f"**{prof_nombre or 'La agenda'}** ya tiene turno en ese horario: {describir_choques(choques)}."
                       + (f"  \n✅ Libres: **{', '.join(libres)}**." if libres else ""))

        if st.button("💾 Guardar cambios", type="primary", width="stretch", key=f"guardar_turno_{turno_id}"):
            if cambiaron and not elegidos:
                st.error("El turno tiene que tener al menos un tratamiento. Si no viene, usá «🚫 Cancelar».")
                return
            if prof_nombre is None:  # sin profesionales cargadas: se conserva el texto anterior
                prof_nombre = t["profesional"]
            servicios = ", ".join(catalogo[i]["nombre"] for i in elegidos) if cambiaron else t["servicios"]
            desc_pct, desc_monto = datos_descuento(nueva_lista, total)
            with db.transaction() as cur:
                if estado == "completado" and t["estado"] != "completado":
                    _anotar_historia(cur, turno_id, t["cliente_id"], nuevo_ini, servicios, prof_nombre)
                cur.execute(
                    """UPDATE turnos SET fecha_inicio=%s, fecha_fin=%s, estado=%s, total=%s, precio_lista=%s,
                                         descuento_porcentaje=%s, descuento_monto=%s, profesional=%s,
                                         profesional_id=%s, servicios=%s, notas=%s WHERE id=%s""",
                    (nuevo_ini, nuevo_fin, estado, total, nueva_lista, desc_pct, desc_monto,
                     prof_nombre, prof_id, servicios, notas or None, turno_id),
                )
                if cambiaron:
                    cur.execute("DELETE FROM turno_tratamientos WHERE turno_id = %s", (turno_id,))
                    for i in elegidos:
                        cur.execute("INSERT INTO turno_tratamientos (turno_id, tratamiento_id, precio) "
                                    "VALUES (%s, %s, %s)", (turno_id, i, precio(i)))
            if choques:
                flash(f"Guardado, pero {prof_nombre or 'la agenda'} ya tiene otro turno en ese horario", "⚠️")
            else:
                flash("Turno actualizado" + (f": {servicios}" if cambiaron else ""))
            ss.cal_fecha = nuevo_ini.date().isoformat()
            invalidar()
            st.rerun()


def seccion_sena(t):
    turno_id = t["id"]
    total = float(t["total"] or 0)
    pagado = float(t["sena_monto"] or 0)
    requerida = sena_requerida(total)
    estado = estado_sena(total, pagado)
    with st.container(border=True):
        if pagado >= total > 0:
            st.success(f"✅ **Pagado por completo:** {money(pagado)}.")
        elif estado == "senado":
            detalle = f" por {t['sena_medio']}" if t["sena_medio"] else ""
            fecha = f" el {naive(t['sena_fecha']):%d/%m/%Y %H:%M}" if t["sena_fecha"] else ""
            st.success(f"💰 **Señado:** {money(pagado)}{detalle}{fecha}. "
                       f"Resta abonar {money(max(0, total - pagado))}"
                       + (" (turno completado sin cobro registrado)." if t["estado"] == "completado"
                          else " el día del turno."))
        elif estado == "parcial":
            st.warning(f"🟠 **Seña parcial:** pagó {money(pagado)} de {money(requerida)}. "
                       f"Faltan {money(requerida - pagado)}.")
        else:
            st.error(f"⚠️ **Sin seña.** Corresponde {money(requerida)} ({porcentaje_sena():.0f}% de {money(total)}).")

        disponible = saldo_cliente(t["cliente_id"])
        falta_turno = max(0.0, total - pagado)
        if disponible > 0 and estado != "senado" and falta_turno > 0:
            usar = min(disponible, max(0.0, requerida - pagado))
            if st.button(f"💳 Usar saldo a favor: {money(usar)} (disponible {money(disponible)})",
                         key=f"usar_saldo_{turno_id}"):
                al_turno, _ = registrar_sena(turno_id, usar, USO_SALDO)
                invalidar()
                flash(f"Se usaron {money(al_turno)} del saldo a favor como seña", "💳")
                st.rerun()
        completado = t["estado"] == "completado"
        with st.form(f"sena_{turno_id}", border=False):
            c1, c2, c3 = st.columns([1, 1, 1.2], vertical_alignment="bottom")
            sugerido = falta_turno if completado else max(0, requerida - pagado)
            monto = c1.number_input("Monto recibido ($)", 0.0, value=float(sugerido), step=500.0,
                                    help="Puede ser más que la seña. Lo que supere el precio del turno "
                                         f"({money(total)}) queda como saldo a favor del cliente.")
            medio = c2.selectbox("Medio de pago", MEDIOS_PAGO)
            if completado:
                etiqueta = "💵 Registrar cobro"
            else:
                etiqueta = "💰 Registrar seña" if estado != "senado" else "💰 Registrar otro pago"
            destacado = (completado and falta_turno > 0) or (not completado and estado != "senado")
            if c3.form_submit_button(etiqueta, type="primary" if destacado else "secondary", width="stretch"):
                if monto <= 0:
                    st.error("Ingresá el monto recibido.")
                else:
                    al_turno, excedente = registrar_sena(
                        turno_id, monto, medio, "pago_turno" if completado else "sena",
                        fecha_de_cobro(t["inicio"]) if completado else None)
                    invalidar()
                    flash(f"Pago de {money(monto)} registrado: {texto_pago(al_turno, excedente)}",
                          "💳" if excedente else "✅")
                    st.rerun()
        if estado != "senado" and not completado:
            url = link_wa(t["telefono"], mensaje("tpl_sena", **datos_turno_msg(t)))
            if url:
                boton_wa(st, "💬 Pedir la seña por WhatsApp", url)
        pagos = db.fetch("SELECT fecha, monto, medio, tipo FROM pagos WHERE turno_id = %s ORDER BY fecha, id",
                         (turno_id,))
        if pagos:
            st.caption("Pagos de este turno: " + " · ".join(
                f"{naive(x['fecha']):%d/%m %H:%M} {TIPOS_PAGO.get(x['tipo'], x['tipo'])} "
                f"{money(x['monto'])} ({x['medio']})" for x in pagos))
        movimientos = db.fetch("SELECT tipo, monto FROM movimientos_saldo WHERE turno_id = %s", (turno_id,))
        excedentes = sum(float(m["monto"]) for m in movimientos if m["tipo"] == "excedente_sena")
        if pagado > 0 or excedentes:
            with st.popover("Anular pagos"):
                st.caption("Usalo solo si se cargó por error. Borra lo pagado del turno, sus registros de "
                           "facturación y los movimientos de saldo que generó (excedentes que quedaron a favor y "
                           "saldo usado, que vuelve al cliente).")
                if excedentes and excedentes > disponible:
                    st.warning(f"Parte del excedente ({money(excedentes)}) ya se usó: el saldo del cliente va a "
                               "quedar negativo.")
                if st.button("Sí, anular los pagos", key=f"anular_sena_{turno_id}"):
                    with db.transaction() as cur:
                        cur.execute("UPDATE turnos SET sena_monto = NULL, sena_fecha = NULL, sena_medio = NULL "
                                    "WHERE id = %s", (turno_id,))
                        cur.execute("DELETE FROM pagos WHERE turno_id = %s", (turno_id,))
                        cur.execute("DELETE FROM movimientos_saldo WHERE turno_id = %s "
                                    "AND tipo IN ('excedente_sena', 'uso_sena')", (turno_id,))
                    invalidar()
                    flash("Pagos anulados", "↩️")
                    st.rerun()


def mostrar_dialogo_pendiente():
    tipo, kwargs = ss.pop("dialogo", (None, None))
    if tipo == "nuevo":
        dialogo_nuevo_turno(**kwargs)
    elif tipo == "turno":
        dialogo_turno(**kwargs)


# --------------------------------------------------------------------------- páginas

def fila_turno(t, prefijo, acciones=True, plantilla="tpl_recordatorio", con_fecha=False):
    c1, c2, c3, c4 = st.columns([1.1, 3, 1.6, 2.4], vertical_alignment="center")
    c1.markdown(f"**{t['inicio']:%d/%m}**  \n{t['inicio']:%H:%M}" if con_fecha else f"**{t['inicio']:%H:%M}**")
    profesional = t["profesional"] if isinstance(t["profesional"], str) and t["profesional"] else SIN_ASIGNAR
    pct = t.get("descuento_porcentaje")
    descuento = f" (🏷️ −{pct:g}%)" if isinstance(pct, (int, float)) and pct > 0 else ""
    c2.markdown(f"{t['cliente']}  \n<span class='muted'>{t['servicios'] or 'Turno'} · {money(t['total'])}{descuento}"
                f" · 👤 {profesional}</span>", unsafe_allow_html=True)
    c3.markdown(chip(t["estado"]) + (f"<br>{chip_sena(t['total'], t['sena_monto'])}"
                                      if t["estado"] in PENDIENTES else ""), unsafe_allow_html=True)
    b1, b2, b3 = c4.columns(3)
    url = link_wa(t["telefono"], mensaje(plantilla, **datos_turno_msg(t)))
    if url:
        boton_wa(b1, "💬", url, "Enviar WhatsApp")
    if b2.button("🔍", key=f"{prefijo}_ver_{t['id']}", help="Ver detalle", width="stretch"):
        abrir_dialogo("turno", turno_id=int(t["id"]))
    if acciones and t["estado"] == "reservado":
        if b3.button("👍", key=f"{prefijo}_conf_{t['id']}", help="Marcar confirmado", width="stretch"):
            cambiar_estado([int(t["id"])], "confirmado")
            invalidar()
            st.rerun()


def pagina_inicio():
    hoy = ahora()
    st.title(f"Hola 👋, hoy es {fecha_larga(hoy)}")
    df = df_turnos()
    clientes = df_clientes()
    if df.empty:
        st.info("Todavía no hay turnos. Cargá tus **tratamientos** y agendá el primer turno desde **📅 Agenda**.")
        return

    dia = pd.Timestamp(hoy.date())
    activos = df[df["estado"].isin(OCUPAN_AGENDA)]
    de_hoy = activos[activos["inicio"].dt.normalize() == dia]
    semana_ini = dia - pd.Timedelta(days=hoy.weekday())
    de_semana = activos[(activos["inicio"] >= semana_ini) & (activos["inicio"] < semana_ini + pd.Timedelta(days=7))]
    mes_ini = dia.replace(day=1)
    del_mes = df[(df["inicio"] >= mes_ini) & (df["inicio"] < mes_ini + pd.offsets.MonthBegin(1))]
    facturado = del_mes.loc[del_mes["estado"] == "completado", "total"].sum()
    proyectado = del_mes.loc[del_mes["estado"].isin(PENDIENTES), "total"].sum()
    ult90 = df[(df["inicio"] >= dia - pd.Timedelta(days=90)) & (df["inicio"] < dia)]
    cerrados = ult90[ult90["estado"].isin(["completado", "ausente"])]
    ausentismo = (cerrados["estado"] == "ausente").mean() * 100 if len(cerrados) else 0
    nuevos = (clientes["creado_en"] >= mes_ini).sum()
    sin_sena = df[df["falta_sena"] & (df["fin"] >= pd.Timestamp(hoy))].sort_values("inicio")

    panel_fechas_especiales(df)

    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric("Turnos hoy", len(de_hoy))
    k2.metric("Turnos esta semana", len(de_semana))
    k3.metric("Facturado en el mes", money(facturado), f"+{money(proyectado)} agendado", delta_color="off")
    k4.metric("⚠️ Turnos sin seña", len(sin_sena),
              help="Turnos próximos (reservados o confirmados) que todavía no tienen la seña completa.")
    k5.metric("Clientes nuevos (mes)", int(nuevos))
    k6.metric("Ausentismo (90 días)", f"{ausentismo:.0f}%",
              help="Turnos marcados como ausente sobre el total de turnos cerrados. Los recordatorios por "
                   "WhatsApp 24 h antes y la seña son las formas más efectivas de bajarlo.")

    panel_gastos_fijos(df)

    if not sin_sena.empty:
        with st.container(border=True):
            st.subheader(f"⚠️ Turnos sin seña ({len(sin_sena)})")
            st.caption("Pedí la seña con 💬 y, cuando la paguen, abrí el turno con 🔍 para registrarla.")
            for _, t in sin_sena.head(15).iterrows():
                fila_turno(t, "sena", acciones=False, plantilla="tpl_sena", con_fecha=True)
            if len(sin_sena) > 15:
                st.caption(f"…y {len(sin_sena) - 15} más. Los ves marcados con ⚠️ en la Agenda.")

    st.write("")
    izq, der = st.columns(2, gap="large")
    with izq:
        st.subheader("📋 Agenda de hoy")
        if de_hoy.empty:
            st.caption("No hay turnos para hoy.")
        for _, t in de_hoy.iterrows():
            fila_turno(t, "hoy", plantilla="tpl_resena" if t["estado"] == "completado" else "tpl_recordatorio")
    with der:
        manana = dia + pd.Timedelta(days=1)
        de_manana = df[(df["inicio"].dt.normalize() == manana) & df["estado"].isin(PENDIENTES)]
        st.subheader("🔔 Recordatorios para mañana")
        st.caption("Enviá el recordatorio y marcá 👍 cuando el cliente confirme.")
        if de_manana.empty:
            st.caption("No hay turnos para mañana.")
        for _, t in de_manana.iterrows():
            fila_turno(t, "man")

    sin_cerrar = df[df["estado"].isin(PENDIENTES) & (df["fin"] < pd.Timestamp(hoy))]
    if not sin_cerrar.empty:
        st.divider()
        st.subheader(f"🧾 Turnos pasados sin cerrar ({len(sin_cerrar)})")
        st.caption("Marcalos como completados o ausentes para que la facturación y el ausentismo sean reales.")
        tabla = sin_cerrar[["id", "inicio", "cliente", "servicios", "total"]].copy()
        tabla.insert(0, "elegir", True)
        editado = st.data_editor(
            tabla, hide_index=True, width="stretch", disabled=["inicio", "cliente", "servicios", "total"],
            column_config={"elegir": st.column_config.CheckboxColumn("✔"), "id": None,
                           "inicio": st.column_config.DatetimeColumn("Fecha", format="DD/MM/YYYY HH:mm"),
                           "total": st.column_config.NumberColumn("Total", format="$%.0f")},
            key="sin_cerrar",
        )
        ids = editado.loc[editado["elegir"], "id"].astype(int).tolist()
        c0, c1, c2, _ = st.columns([1.4, 1, 1, 1.6], vertical_alignment="bottom")
        medio_resto = c0.selectbox("Cobro de lo que resta", ["No registrar cobro"] + MEDIOS_PAGO,
                                   help="Al completarlos, registra el cobro de lo que faltaba pagar de cada turno "
                                        "(con la fecha del turno) en 💵 Facturación.")
        if c1.button(f"✅ Completados ({len(ids)})", disabled=not ids, width="stretch"):
            cobrados = 0
            if medio_resto in MEDIOS_PAGO:
                with db.transaction() as cur:
                    for _, fila in sin_cerrar[sin_cerrar["id"].isin(ids)].iterrows():
                        resta = float(fila["total"]) - float(fila["sena_monto"] or 0)
                        if resta > 0:
                            aplicar_pago_sena(cur, int(fila["id"]), resta, medio_resto, "pago_turno",
                                              fecha_de_cobro(fila["inicio"]))
                            cobrados += 1
            cambiar_estado(ids, "completado")
            invalidar()
            flash(f"{len(ids)} turnos marcados como completados"
                  + (f"; {cobrados} cobros registrados ({medio_resto})" if cobrados else ""))
            st.rerun()
        if c2.button(f"🚫 Ausentes ({len(ids)})", disabled=not ids, width="stretch"):
            cambiar_estado(ids, "ausente")
            invalidar()
            flash(f"{len(ids)} turnos marcados como ausentes")
            st.rerun()

    st.divider()
    g1, g2 = st.columns(2, gap="large")
    hechos = df[df["estado"] == "completado"]
    with g1:
        st.subheader("💰 Facturación por semana")
        desde = semana_ini - pd.Timedelta(weeks=11)
        serie = (hechos[hechos["inicio"] >= desde]
                 .assign(semana=lambda d: d["inicio"].dt.to_period("W-SUN").dt.start_time)
                 .groupby("semana")["total"].sum())
        serie = serie.reindex(pd.date_range(desde, semana_ini, freq="7D"), fill_value=0)
        st.bar_chart(serie, color="#D6457A", y_label="$", x_label="Semana (desde el lunes)")
    with g2:
        st.subheader("⭐ Tratamientos más pedidos (90 días)")
        recientes = df[df["estado"].isin(OCUPAN_AGENDA) & (df["inicio"] >= dia - pd.Timedelta(days=90))]
        top = (recientes["servicios"].dropna().str.split(r",\s*").explode().str.strip()
               .loc[lambda s: s != ""].value_counts().head(8))
        if top.empty:
            st.caption("Sin datos todavía.")
        else:
            st.bar_chart(top, color="#8A63C9", horizontal=True, x_label="Turnos")


def vista_previa_turno(t, icono, sena):
    """Texto del turno en el calendario: una línea por dato. Se ve completo al pasar el mouse."""
    precio = money(t["total"])
    if t["descuento_porcentaje"]:
        precio += f" (−{t['descuento_porcentaje']:g}%)"
    estado = ESTADOS.get(t["estado"], (t["estado"],))[0]
    if sena == "senado":
        estado += f" · 💰 Señado {money(t['sena_monto'])}"
    elif sena:
        falta = sena_requerida(t["total"]) - t["sena_monto"]
        estado += f" · {SENA_ESTADOS[sena][2]} {SENA_ESTADOS[sena][0]} (falta {money(falta)})"
    lineas = [
        f"{icono}{t['nombre']} {t['apellido']}",
        t["servicios"] or "Turno",
        f"👤 {t['profesional'] or SIN_ASIGNAR} · {precio}",
        estado,
    ]
    if t["telefono"]:
        lineas.append(f"📞 {t['telefono']}")
    if t["notas"]:
        nota = " ".join(t["notas"].split())
        lineas.append(f"📝 {nota[:90]}{'…' if len(nota) > 90 else ''}")
    return "\n".join(lineas)


def pagina_agenda():
    st.title("📅 Agenda")
    ss.setdefault("cal_key", 0)
    ss.setdefault("cal_vista", "timeGridWeek")
    ss.setdefault("cal_fecha", ahora().date().isoformat())

    turnos = q_turnos()
    # 0 representa "Sin asignar" (los ids reales de profesionales empiezan en 1).
    opciones_prof = [p["id"] for p in q_profesionales() if p["activo"]]
    if any(not t["profesional_id"] for t in turnos):
        opciones_prof.append(0)
    if "cal_pros" in ss:
        ss.cal_pros = [i for i in ss.cal_pros if i in opciones_prof]

    c1, c2, c3, c4 = st.columns([1.2, 3.2, 1.2, 1.6], vertical_alignment="bottom")
    if c1.button("➕ Nuevo turno", type="primary", width="stretch"):
        unica = ss.get("cal_pros") or []
        abrir_dialogo("nuevo", profesional_id=unica[0] if len(unica) == 1 and unica[0] else None)
    filtro = c2.multiselect("Profesionales", opciones_prof, key="cal_pros", placeholder="Todas las profesionales",
                            format_func=lambda i: nombre_profesional(i) if i else SIN_ASIGNAR)
    ver_cancelados = c3.toggle("Cancelados", value=False)
    color_por = c4.segmented_control("Color por", ["Estado", "Profesional"], default="Estado", key="cal_color") \
        or "Estado"

    if color_por == "Estado":
        leyenda = " ".join(chip(e) for e in ESTADOS)
    else:
        leyenda = " ".join(f'<span class="chip" style="background:{color_profesional(i)}">'
                           f'{nombre_profesional(i) if i else SIN_ASIGNAR}</span>' for i in (filtro or opciones_prof))
    st.markdown(leyenda + "<br><span class='muted'>⚠️ sin seña · 🟠 seña parcial · 💰 señado</span>",
                unsafe_allow_html=True)

    eventos = []
    for t in turnos:
        if t["estado"] == "cancelado" and not ver_cancelados:
            continue
        if filtro and (t["profesional_id"] or 0) not in filtro:
            continue
        if color_por == "Estado":
            color = ESTADOS.get(t["estado"], ESTADOS["reservado"])[1]
        else:
            color = color_profesional(t["profesional_id"])
        sena = estado_sena(t["total"], t["sena_monto"]) if t["estado"] in PENDIENTES else None
        icono = SENA_ESTADOS[sena][2] + " " if sena else ""
        eventos.append({
            "id": str(t["id"]),
            "title": vista_previa_turno(t, icono, sena),
            "start": t["inicio"].isoformat(),
            "end": t["fin"].isoformat(),
            "backgroundColor": color,
            "borderColor": SENA_ESTADOS["sin_sena"][1] if sena and sena != "senado" else color,
            "classNames": ["sin-sena"] if sena and sena != "senado" else [],
            "textColor": "#ffffff",
        })

    opciones = {
        "locale": "es",
        # El calendario trabaja en "UTC" para que las horas se muestren y devuelvan tal cual
        # están en la base (hora de Argentina), sin depender de la zona del navegador.
        "timeZone": "UTC",
        "now": ahora().replace(second=0).isoformat(),
        "initialView": ss.cal_vista,
        "initialDate": ss.cal_fecha,
        "headerToolbar": {"left": "prev,next today", "center": "title",
                          "right": "dayGridMonth,timeGridWeek,timeGridDay,listWeek"},
        "buttonText": {"today": "Hoy", "month": "Mes", "week": "Semana", "day": "Día", "list": "Lista"},
        "firstDay": 1,
        "slotMinTime": "08:00:00",
        "slotMaxTime": "21:00:00",
        "slotDuration": "00:30:00",
        "snapDuration": "00:15:00",
        "slotLabelFormat": {"hour": "2-digit", "minute": "2-digit", "hour12": False},
        "eventTimeFormat": {"hour": "2-digit", "minute": "2-digit", "hour12": False},
        "allDaySlot": False,
        "nowIndicator": True,
        "selectable": True,
        "selectMirror": True,
        "selectLongPressDelay": 300,
        "editable": True,
        "dayMaxEvents": True,
        "businessHours": {"daysOfWeek": [1, 2, 3, 4, 5, 6], "startTime": "09:00", "endTime": "20:00"},
        "height": 760,
    }
    estado = calendar(
        events=eventos,
        options=opciones,
        custom_css=CALENDAR_CSS,
        callbacks=["select", "eventClick", "eventChange"],
        key=f"agenda_{ss.cal_key}",
    ) or {}
    st.caption("Tip: arrastrá sobre un horario libre para crear un turno, hacé clic en un turno para verlo "
               "y arrastralo para reprogramarlo.")

    callback = estado.get("callback")
    # Cada callback trae la vista activa: se recuerda para que el calendario vuelva a la misma vista.
    vista = (estado.get(callback) or {}).get("view") or {} if callback else {}
    ss.cal_vista = vista.get("type", ss.cal_vista)

    # Cada acción se procesa una sola vez: se cambia la key del calendario para descartar el evento.
    if callback == "select":
        sel = estado["select"]
        ini, fin = parse_iso(sel["start"]), parse_iso(sel["end"])
        if sel.get("allDay"):
            ini = ini.replace(hour=10, minute=0)
            duracion = None
        else:
            minutos = int((fin - ini).total_seconds() // 60)
            duracion = minutos if minutos > 30 else None
        ss.cal_fecha = ini.date().isoformat()
        ss.cal_key += 1
        # Si la agenda está filtrada por una sola profesional, el turno se le asigna a ella.
        unica = filtro[0] if len(filtro) == 1 and filtro[0] else None
        abrir_dialogo("nuevo", inicio=ini, duracion=duracion, profesional_id=unica)
    elif callback == "eventClick":
        evento = estado["eventClick"]["event"]
        ss.cal_fecha = parse_iso(evento["start"]).date().isoformat()
        ss.cal_key += 1
        abrir_dialogo("turno", turno_id=int(evento["id"]))
    elif callback == "eventChange":
        evento = estado["eventChange"]["event"]
        ini = parse_iso(evento["start"])
        fin = parse_iso(evento["end"]) if evento.get("end") else ini + timedelta(hours=1)
        movido = db.execute("UPDATE turnos SET fecha_inicio = %s, fecha_fin = %s WHERE id = %s "
                            "RETURNING profesional_id", (ini, fin, int(evento["id"])))
        prof_id = movido["profesional_id"] if movido else None
        choques = superposiciones(ini, fin, prof_id, int(evento["id"]))
        if choques:
            flash(f"Turno movido, pero {nombre_profesional(prof_id)} ya tiene otro turno en ese horario: "
                  f"{describir_choques(choques)}", "⚠️")
        else:
            flash(f"Turno movido a {fecha_larga(ini)} {ini:%H:%M} hs", "📅")
        ss.cal_fecha = ini.date().isoformat()
        invalidar()
        st.rerun()


def historia_clinica(cliente_id, nombre_cliente):
    hc = db.fetch_one(
        """SELECT alergias, medicacion, contraindicaciones, antecedentes, consentimiento_fecha, actualizado_en
           FROM historias_clinicas WHERE cliente_id = %s""", (cliente_id,)) or {}
    alerta_antecedentes(cliente_id)

    with st.expander("⚕️ Antecedentes", expanded=not any(hc.get(k) for k in ("alergias", "medicacion",
                                                                            "contraindicaciones", "antecedentes"))):
        with st.form(f"antecedentes_{cliente_id}"):
            c1, c2 = st.columns(2)
            alergias = c1.text_area("Alergias", hc.get("alergias") or "", height=80,
                                    placeholder="Ej.: látex, lidocaína, ácido salicílico")
            medicacion = c2.text_area("Medicación actual", hc.get("medicacion") or "", height=80,
                                      placeholder="Ej.: anticoagulantes, isotretinoína")
            contra = c1.text_area("Contraindicaciones", hc.get("contraindicaciones") or "", height=80,
                                  placeholder="Ej.: embarazo, marcapasos, implantes metálicos")
            otros = c2.text_area("Otros antecedentes", hc.get("antecedentes") or "", height=80,
                                 placeholder="Tipo de piel, cirugías, tratamientos previos…")
            consentimiento = st.date_input("Consentimiento informado firmado el", hc.get("consentimiento_fecha"),
                                           format="DD/MM/YYYY", max_value=ahora().date())
            if hc.get("actualizado_en"):
                st.caption(f"Última actualización: {naive(hc['actualizado_en']):%d/%m/%Y %H:%M}")
            if st.form_submit_button("💾 Guardar antecedentes", type="primary"):
                db.execute(
                    """INSERT INTO historias_clinicas (cliente_id, alergias, medicacion, contraindicaciones,
                                                      antecedentes, consentimiento_fecha, actualizado_en)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (cliente_id) DO UPDATE SET
                           alergias = EXCLUDED.alergias, medicacion = EXCLUDED.medicacion,
                           contraindicaciones = EXCLUDED.contraindicaciones, antecedentes = EXCLUDED.antecedentes,
                           consentimiento_fecha = EXCLUDED.consentimiento_fecha,
                           actualizado_en = EXCLUDED.actualizado_en""",
                    (cliente_id, alergias.strip() or None, medicacion.strip() or None, contra.strip() or None,
                     otros.strip() or None, consentimiento, ahora()),
                )
                flash("Antecedentes guardados")
                st.rerun()

    with st.form(f"entrada_{cliente_id}", clear_on_submit=True):
        st.markdown("**Nueva entrada**")
        texto = st.text_area("Evolución / observaciones", height=110, label_visibility="collapsed",
                             placeholder="Qué se hizo, productos y parámetros usados, cómo respondió la piel, "
                                         "indicaciones para la casa…")
        c1, c2 = st.columns([2, 1])
        autor = c1.text_input("Profesional", ss.get("autor", ""), placeholder="Quién escribe la nota")
        fecha = c2.date_input("Fecha", ahora().date(), format="DD/MM/YYYY", max_value=ahora().date())
        if st.form_submit_button("➕ Agregar a la historia", type="primary"):
            if not texto.strip():
                st.error("Escribí el contenido de la entrada.")
            else:
                ss.autor = autor.strip()
                momento = ahora() if fecha == ahora().date() else datetime.combine(fecha, datetime.min.time())
                db.execute("INSERT INTO historia_entradas (cliente_id, fecha, tipo, texto, autor) "
                           "VALUES (%s, %s, 'nota', %s, %s)", (cliente_id, momento, texto.strip(), autor.strip() or None))
                flash("Entrada agregada a la historia clínica")
                st.rerun()

    entradas = db.fetch("SELECT id, fecha, tipo, texto, autor FROM historia_entradas "
                        "WHERE cliente_id = %s ORDER BY fecha DESC, id DESC", (cliente_id,))
    if not entradas:
        st.caption("Todavía no hay entradas. Al completar un turno se registra automáticamente.")
        return
    exportado = "\n\n".join(
        f"[{naive(e['fecha']):%d/%m/%Y %H:%M}] {e['autor'] or ''}\n{e['texto']}" for e in reversed(entradas))
    st.download_button("⬇️ Descargar historia (.txt)", f"Historia clínica — {nombre_cliente}\n\n{exportado}",
                       file_name=f"historia_{nombre_cliente.replace(' ', '_')}.txt")
    for e in entradas:
        with st.container(border=True):
            c1, c2 = st.columns([10, 1])
            icono = "💆" if e["tipo"] == "turno" else "📝"
            c1.markdown(f"{icono} **{naive(e['fecha']):%d/%m/%Y %H:%M}**"
                        + (f" · <span class='muted'>{e['autor']}</span>" if e["autor"] else ""),
                        unsafe_allow_html=True)
            with c2.popover("⋯"):
                if st.button("🗑️ Borrar entrada", key=f"borrar_entrada_{e['id']}"):
                    db.execute("DELETE FROM historia_entradas WHERE id = %s", (e["id"],))
                    flash("Entrada borrada", "🗑️")
                    st.rerun()
            st.markdown(e["texto"])


DIAS_CORTOS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def proximos_turnos():
    """{cliente_id: [turnos reservados/confirmados que todavía no terminaron, del más cercano al más lejano]}."""
    momento = ahora()
    por_cliente = {}
    for t in q_turnos():  # ya vienen ordenados por fecha
        if t["estado"] in PENDIENTES and t["fin"] >= momento:
            por_cliente.setdefault(t["cliente_id"], []).append(t)
    return por_cliente


def etiqueta_proximo(turnos):
    """Texto corto para el buscador: «📅 jue 23/10 10:00 (+1)»."""
    if not turnos:
        return ""
    t = turnos[0]
    extra = f" (+{len(turnos) - 1})" if len(turnos) > 1 else ""
    return f" · 📅 {DIAS_CORTOS[t['inicio'].weekday()]} {t['inicio']:%d/%m %H:%M}{extra}"


def etiqueta_saldo(cliente_id):
    saldo = saldo_cliente(cliente_id)
    return f" · 💳 {money(saldo)} a favor" if saldo > 0 else ""


def lista_proximos_turnos(turnos, prefijo):
    for t in turnos:
        c1, c2, c3, c4 = st.columns([2.2, 4, 2, 0.8], vertical_alignment="center")
        c1.markdown(f"**{fecha_larga(t['inicio']).capitalize()}**  \n{t['inicio']:%H:%M} a {t['fin']:%H:%M} hs")
        c2.markdown(f"{t['servicios'] or 'Turno'}  \n<span class='muted'>👤 {t['profesional'] or SIN_ASIGNAR} · "
                    f"{money(t['total'])}</span>", unsafe_allow_html=True)
        c3.markdown(f"{chip(t['estado'])}<br>{chip_sena(t['total'], t['sena_monto'])}", unsafe_allow_html=True)
        if c4.button("🔍", key=f"{prefijo}_{t['id']}", help="Abrir turno", width="stretch"):
            abrir_dialogo("turno", turno_id=int(t["id"]))


def seccion_saldo(cliente_id):
    saldo = saldo_cliente(cliente_id)
    movimientos = db.fetch("SELECT fecha, monto, concepto FROM movimientos_saldo WHERE cliente_id = %s "
                           "ORDER BY fecha DESC, id DESC", (cliente_id,))
    titulo = (f"💳 Saldo a favor: **{money(saldo)}**" if saldo > 0 else
              f"💳 Saldo: **{money(saldo)}** (negativo)" if saldo < 0 else "💳 Sin saldo a favor")
    with st.expander(titulo, expanded=saldo != 0):
        st.caption("Se suma cuando un pago supera el precio del turno o al pasar la seña de un turno cancelado. "
                   "Se usa como seña de otro turno desde el detalle del turno, o se ajusta acá a mano.")
        with st.form(f"ajuste_saldo_{cliente_id}", border=False):
            c1, c2, c3, c4 = st.columns([1.3, 1, 2, 1], vertical_alignment="bottom")
            accion = c1.selectbox("Movimiento", ["Descontar (se usó)", "Sumar"])
            monto = c2.number_input("Monto ($)", 0.0, step=500.0)
            concepto = c3.text_input("Motivo", placeholder="Ej.: pagó el saldo del turno con su saldo a favor")
            if c4.form_submit_button("Guardar", width="stretch"):
                if monto <= 0 or not concepto.strip():
                    st.error("Ingresá el monto y el motivo.")
                else:
                    signo = -1 if accion.startswith("Descontar") else 1
                    with db.transaction() as cur:
                        mover_saldo(cur, cliente_id, signo * monto, "ajuste", concepto.strip())
                    invalidar()
                    flash(f"Saldo {'descontado' if signo < 0 else 'sumado'}: {money(monto)}", "💳")
                    st.rerun()
        if movimientos:
            vista = pd.DataFrame(movimientos)
            vista["fecha"] = pd.to_datetime(vista["fecha"])
            vista["monto"] = vista["monto"].astype(float)
            st.dataframe(vista, hide_index=True, width="stretch", column_config={
                "fecha": st.column_config.DatetimeColumn("Fecha", format="DD/MM/YYYY HH:mm"),
                "monto": st.column_config.NumberColumn("Monto", format="$%.0f"),
                "concepto": "Motivo"})


def ficha_cliente(c, turnos):
    st.button("← Volver al listado", on_click=lambda: ss.update(cliente_sel=None))
    edad = c["edad"]
    if pd.notna(c["fecha_nacimiento"]):
        nac = c["fecha_nacimiento"].date()
        hoy = ahora().date()
        edad = hoy.year - nac.year - ((hoy.month, hoy.day) < (nac.month, nac.day))
    st.subheader(f"{c['nombre']} {c['apellido']}")
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Visitas", int(c["visitas"]))
    k2.metric("Total gastado", money(c["gastado"]))
    k3.metric("Última visita", c["ultima_visita"].strftime("%d/%m/%Y") if pd.notna(c["ultima_visita"]) else "—")
    k4.metric("Próximo turno", c["proximo_turno"].strftime("%d/%m %H:%M") if pd.notna(c["proximo_turno"]) else "—")
    seccion_saldo(int(c["id"]))

    b1, b2, _ = st.columns([1, 1, 2])
    if b1.button("📅 Agendar turno", type="primary", width="stretch"):
        abrir_dialogo("nuevo", cliente_id=int(c["id"]))
    url = link_wa(c["telefono"], f"¡Hola {c['nombre']}! ")
    if url:
        boton_wa(b2, "💬 Abrir WhatsApp", url)

    proximos = proximos_turnos().get(int(c["id"]), [])
    if proximos:
        with st.container(border=True):
            st.markdown(f"**📅 Próximos turnos ({len(proximos)})**")
            lista_proximos_turnos(proximos, f"ficha_prox_{c['id']}")
    else:
        st.caption("📅 No tiene turnos próximos.")

    tab_datos, tab_hc, tab_turnos = st.tabs(["Datos", "Historia clínica", "Turnos"])
    with tab_datos, st.form(f"cliente_{c['id']}"):
        c1, c2 = st.columns(2)
        nombre = c1.text_input("Nombre *", c["nombre"])
        apellido = c2.text_input("Apellido *", c["apellido"])
        telefono = c1.text_input("WhatsApp", c["telefono"] if isinstance(c["telefono"], str) else "")
        email = c2.text_input("Email", c["email"] if isinstance(c["email"], str) else "")
        domicilio = st.text_input("Domicilio", c["domicilio"] if isinstance(c["domicilio"], str) else "")
        nacimiento = c1.date_input(
            "Fecha de nacimiento", c["fecha_nacimiento"].date() if pd.notna(c["fecha_nacimiento"]) else None,
            min_value=date(1920, 1, 1), max_value=ahora().date(), format="DD/MM/YYYY")
        edad_in = c2.number_input("Edad", 0, 120, int(edad) if pd.notna(edad) else 0,
                                  help="Se calcula sola si cargás la fecha de nacimiento.")
        origen_actual = c["origen"] if c["origen"] in ORIGENES else None
        origen = c1.selectbox("¿Cómo nos conoció?", ORIGENES,
                              index=ORIGENES.index(origen_actual) if origen_actual else None, placeholder="—")
        acepta = c2.checkbox("Acepta recibir promociones por WhatsApp", bool(c["acepta_mensajes"]))
        if st.form_submit_button("💾 Guardar datos", type="primary"):
            if not (nombre.strip() and apellido.strip()):
                st.error("Nombre y apellido son obligatorios.")
            else:
                db.execute(
                    """UPDATE clientes SET nombre=%s, apellido=%s, telefono=%s, email=%s, domicilio=%s,
                                           fecha_nacimiento=%s, edad=%s, origen=%s, acepta_mensajes=%s
                       WHERE id=%s""",
                    (nombre.strip(), apellido.strip(), telefono.strip() or None, email.strip() or None,
                     domicilio.strip() or None, nacimiento, edad_in or None, origen, acepta, int(c["id"])),
                )
                invalidar()
                flash("Datos del cliente actualizados")
                st.rerun()

    with tab_hc:
        historia_clinica(int(c["id"]), f"{c['nombre']} {c['apellido']}")

    with tab_turnos:
        propios = turnos[turnos["cliente_id"] == c["id"]].sort_values("inicio", ascending=False)
        if propios.empty:
            st.caption("Todavía no tiene turnos.")
        else:
            vista = propios[["inicio", "servicios", "profesional", "estado", "total", "descuento_porcentaje",
                             "sena_monto", "sena"]].copy()
            vista["descuento_porcentaje"] = vista["descuento_porcentaje"].map(lambda p: f"{p:g}%" if p else "")
            vista["profesional"] = vista["profesional"].fillna(SIN_ASIGNAR)
            vista["estado"] = vista["estado"].map(lambda e: ESTADOS.get(e, (e,))[0])
            vista["sena"] = vista["sena"].map(lambda s: " ".join(SENA_ESTADOS[s][2::-2]))
            st.dataframe(vista, hide_index=True, width="stretch", column_config={
                "inicio": st.column_config.DatetimeColumn("Fecha", format="DD/MM/YYYY HH:mm"),
                "servicios": "Servicios", "profesional": "Profesional", "estado": "Estado",
                "total": st.column_config.NumberColumn("Total", format="$%.0f"),
                "descuento_porcentaje": "Descuento",
                "sena_monto": st.column_config.NumberColumn("Seña pagada", format="$%.0f"),
                "sena": "Seña"})


def pagina_clientes():
    st.title("👥 Clientes")
    clientes = df_clientes()

    with st.expander("➕ Registrar cliente nuevo", expanded=clientes.empty):
        with st.form("nuevo_cliente", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            nombre = c1.text_input("Nombre *")
            apellido = c2.text_input("Apellido *")
            telefono = c3.text_input("WhatsApp *", placeholder="11 2345 6789")
            email = c1.text_input("Email")
            nacimiento = c2.date_input("Fecha de nacimiento", None, min_value=date(1920, 1, 1),
                                       max_value=ahora().date(), format="DD/MM/YYYY")
            origen = c3.selectbox("¿Cómo nos conoció?", ORIGENES, index=None, placeholder="—")
            domicilio = st.text_input("Domicilio")
            acepta = st.checkbox("Acepta recibir promociones por WhatsApp", True)
            if st.form_submit_button("Registrar", type="primary"):
                tel = telefono_wa(telefono)
                repetido = clientes[clientes["telefono"].map(telefono_wa) == tel] if tel else clientes.iloc[0:0]
                if not (nombre.strip() and apellido.strip() and telefono.strip()):
                    st.error("Nombre, apellido y WhatsApp son obligatorios.")
                elif not repetido.empty:
                    st.error(f"Ya existe un cliente con ese teléfono: {repetido.iloc[0]['cliente']}.")
                else:
                    nuevo = db.execute(
                        """INSERT INTO clientes (nombre, apellido, telefono, email, domicilio, fecha_nacimiento,
                                                 origen, acepta_mensajes)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                        (nombre.strip(), apellido.strip(), telefono.strip(), email.strip() or None,
                         domicilio.strip() or None, nacimiento, origen, acepta),
                    )
                    invalidar()
                    flash(f"Cliente {nombre} {apellido} registrado")
                    ir_a("👥 Clientes", nuevo["id"])
                    st.rerun()

    if clientes.empty:
        return
    proximos = proximos_turnos()
    nombres = {int(c["id"]): f"{c['apellido']}, {c['nombre']} · "
                             f"{c['telefono'] if isinstance(c['telefono'], str) and c['telefono'] else 's/tel'}"
                             f"{etiqueta_proximo(proximos.get(int(c['id'])))}{etiqueta_saldo(c['id'])}"
               for _, c in clientes.iterrows()}
    if ss.get("cliente_sel") not in nombres:
        ss.cliente_sel = None
    st.selectbox("Abrir ficha", list(nombres), index=None, format_func=nombres.get, key="cliente_sel",
                 placeholder="🔎 Buscá por nombre, apellido o teléfono…", label_visibility="collapsed")
    st.caption(f"📅 = tiene turno próximo (fecha del más cercano; «+N» si tiene más). "
               f"{len(proximos)} clientes con turnos próximos.")

    if ss.cliente_sel is not None:
        ficha_cliente(clientes.set_index("id", drop=False).loc[ss.cliente_sel], df_turnos())
        return

    st.caption(f"{len(clientes)} clientes registrados")
    st.dataframe(
        clientes[["cliente", "telefono", "visitas", "gastado", "ultima_visita", "proximo_turno", "origen"]],
        hide_index=True, width="stretch",
        column_config={
            "cliente": "Cliente", "telefono": "WhatsApp", "visitas": "Visitas", "origen": "Origen",
            "gastado": st.column_config.NumberColumn("Gastado", format="$%.0f"),
            "ultima_visita": st.column_config.DateColumn("Última visita", format="DD/MM/YYYY"),
            "proximo_turno": st.column_config.DatetimeColumn("Próximo turno", format="DD/MM HH:mm"),
        },
    )


def pagina_tratamientos():
    st.title("💄 Tratamientos y profesionales")
    tab_trat, tab_prof = st.tabs(["💄 Tratamientos", "👩‍⚕️ Profesionales"])
    with tab_trat:
        editor_tratamientos()
    with tab_prof:
        gestion_profesionales()


def gestion_profesionales():
    st.caption("Cada turno se asigna a una profesional. Dos turnos pueden estar **en el mismo horario** si los "
               "atienden profesionales distintas; la app avisa solo cuando una misma profesional queda con dos "
               "turnos a la vez. Para que alguien deje de aparecer al agendar, desmarcá **Activa**.")
    original = pd.DataFrame(q_profesionales(), columns=["id", "nombre", "activo"])
    editado = st.data_editor(
        original, num_rows="dynamic", hide_index=True, width="stretch", key="editor_profesionales",
        column_config={
            "id": None,
            "nombre": st.column_config.TextColumn("Profesional", required=True),
            "activo": st.column_config.CheckboxColumn("Activa", default=True),
        },
    )
    if st.button("💾 Guardar profesionales", type="primary"):
        nombres = [n.strip().lower() for n in editado["nombre"] if isinstance(n, str) and n.strip()]
        if len(nombres) != len(set(nombres)):
            st.error("Hay dos profesionales con el mismo nombre. Si son la misma persona, usá **Unificar** más abajo.")
        else:
            ids_editados = set()
            with db.transaction() as cur:
                for _, fila in editado.iterrows():
                    nombre = fila["nombre"].strip() if isinstance(fila["nombre"], str) else ""
                    if not nombre:
                        continue
                    activo = bool(fila["activo"]) if pd.notna(fila["activo"]) else True
                    if pd.isna(fila["id"]):
                        cur.execute("INSERT INTO profesionales (nombre, activo) VALUES (%s, %s)", (nombre, activo))
                    else:
                        pid = int(fila["id"])
                        ids_editados.add(pid)
                        cur.execute("UPDATE profesionales SET nombre = %s, activo = %s WHERE id = %s",
                                    (nombre, activo, pid))
                        cur.execute("UPDATE turnos SET profesional = %s WHERE profesional_id = %s", (nombre, pid))
                for borrado in set(original["id"].astype(int)) - ids_editados:
                    cur.execute("SELECT 1 FROM turnos WHERE profesional_id = %s LIMIT 1", (borrado,))
                    if cur.fetchone():
                        cur.execute("UPDATE profesionales SET activo = FALSE WHERE id = %s", (borrado,))
                    else:
                        cur.execute("DELETE FROM profesionales WHERE id = %s", (borrado,))
            invalidar()
            flash("Profesionales guardadas")
            st.rerun()

    profesionales = q_profesionales()
    if len(profesionales) >= 2:
        with st.expander("🔀 Unificar profesionales duplicadas"):
            st.caption("Si la misma persona quedó cargada dos veces (por ejemplo «Karina» y «Karina Ordoñez»), "
                       "pasá todos los turnos a un solo nombre. El nombre que se unifica se elimina.")
            ids = [p["id"] for p in profesionales]
            c1, c2, c3 = st.columns([2, 2, 1.2], vertical_alignment="bottom")
            origen = c1.selectbox("Unificar", ids, format_func=nombre_profesional, index=None,
                                  placeholder="Nombre a eliminar", key="unificar_origen")
            destino = c2.selectbox("dentro de", [i for i in ids if i != origen], format_func=nombre_profesional,
                                   index=None, placeholder="Nombre que queda", key="unificar_destino")
            if c3.button("Unificar", disabled=not (origen and destino), width="stretch"):
                with db.transaction() as cur:
                    cur.execute("UPDATE turnos SET profesional_id = %s, profesional = %s WHERE profesional_id = %s",
                                (destino, nombre_profesional(destino), origen))
                    movidos = cur.rowcount
                    cur.execute("DELETE FROM profesionales WHERE id = %s", (origen,))
                invalidar()
                flash(f"{movidos} turno(s) pasados a {nombre_profesional(destino)}")
                st.rerun()

    df = df_turnos()
    if profesionales and not df.empty:
        st.markdown("**📊 Este mes por profesional**")
        mes_ini = pd.Timestamp(ahora().date()).replace(day=1)
        mes = df[(df["inicio"] >= mes_ini) & (df["inicio"] < mes_ini + pd.offsets.MonthBegin(1))].copy()
        mes["profesional"] = mes["profesional"].fillna(SIN_ASIGNAR)
        resumen = mes.groupby("profesional").agg(
            completados=("estado", lambda s: (s == "completado").sum()),
            agendados=("estado", lambda s: s.isin(PENDIENTES).sum()),
            facturado=("total", lambda s: s[mes.loc[s.index, "estado"] == "completado"].sum()),
            sin_sena=("falta_sena", "sum"),
        ).reset_index().sort_values("facturado", ascending=False)
        st.dataframe(resumen, hide_index=True, width="stretch", column_config={
            "profesional": "Profesional", "completados": "Turnos completados", "agendados": "Turnos agendados",
            "facturado": st.column_config.NumberColumn("Facturado", format="$%.0f"),
            "sin_sena": "⚠️ Sin seña"})


def editor_tratamientos():
    st.caption("Editá directamente en la tabla. La **duración** se usa para calcular el fin del turno en la agenda. "
               "Para dejar de ofrecer un tratamiento desmarcá **Activo** (así se conserva el historial).")
    columnas = ["id", "nombre", "precio", "duracion_min", "activo", "descripcion"]
    original = pd.DataFrame(q_tratamientos(), columns=columnas)
    editado = st.data_editor(
        original, num_rows="dynamic", hide_index=True, width="stretch", key="editor_tratamientos",
        column_config={
            "id": None,
            "nombre": st.column_config.TextColumn("Tratamiento", required=True),
            "precio": st.column_config.NumberColumn("Precio", min_value=0, step=500, format="$%.0f", required=True),
            "duracion_min": st.column_config.NumberColumn("Duración (min)", min_value=15, max_value=720, step=15,
                                                          default=60, required=True),
            "activo": st.column_config.CheckboxColumn("Activo", default=True),
            "descripcion": st.column_config.TextColumn("Descripción"),
        },
    )
    if st.button("💾 Guardar cambios", type="primary"):
        orig = original.set_index("id")
        ids_editados = set()
        with db.transaction() as cur:
            for _, fila in editado.iterrows():
                nombre = fila["nombre"].strip() if isinstance(fila["nombre"], str) else ""
                if not nombre:
                    continue
                valores = (nombre,
                           float(fila["precio"]) if pd.notna(fila["precio"]) else 0.0,
                           int(fila["duracion_min"]) if pd.notna(fila["duracion_min"]) else 60,
                           bool(fila["activo"]) if pd.notna(fila["activo"]) else True,
                           fila["descripcion"] if isinstance(fila["descripcion"], str) and fila["descripcion"] else None)
                if pd.isna(fila["id"]):
                    cur.execute("""INSERT INTO tratamientos (nombre, precio, duracion_min, activo, descripcion)
                                   VALUES (%s, %s, %s, %s, %s)""", valores)
                else:
                    ids_editados.add(int(fila["id"]))
                    cur.execute("""UPDATE tratamientos SET nombre=%s, precio=%s, duracion_min=%s, activo=%s,
                                   descripcion=%s WHERE id=%s""", (*valores, int(fila["id"])))
            for borrado in set(orig.index.astype(int)) - ids_editados:
                cur.execute("SELECT 1 FROM turno_tratamientos WHERE tratamiento_id = %s LIMIT 1", (borrado,))
                if cur.fetchone():
                    cur.execute("UPDATE tratamientos SET activo = FALSE WHERE id = %s", (borrado,))
                else:
                    cur.execute("DELETE FROM tratamientos WHERE id = %s", (borrado,))
        invalidar()
        flash("Tratamientos guardados")
        st.rerun()
    actualizar_precios_futuros()


def turnos_con_precio_viejo():
    """Turnos futuros pendientes cuyos tratamientos tienen hoy otro precio en el catálogo."""
    filas = db.fetch(
        """SELECT t.id, t.fecha_inicio, t.servicios, t.total, t.descuento_porcentaje, t.sena_monto,
                  c.nombre || ' ' || COALESCE(c.apellido, '') AS cliente,
                  SUM(tr.precio) AS lista_nueva
           FROM turnos t
           JOIN clientes c ON c.id = t.cliente_id
           JOIN turno_tratamientos tt ON tt.turno_id = t.id
           JOIN tratamientos tr ON tr.id = tt.tratamiento_id
           WHERE t.fecha_inicio >= %s AND t.estado IN %s
           GROUP BY t.id, c.nombre, c.apellido
           HAVING BOOL_OR(tt.precio IS DISTINCT FROM tr.precio)
           ORDER BY t.fecha_inicio""",
        (ahora(), PENDIENTES),
    )
    for f in filas:
        f["total"] = float(f["total"] or 0)
        f["nuevo_total"] = aplicar_descuento(float(f["lista_nueva"]), float(f["descuento_porcentaje"] or 0))
        f["sena_monto"] = float(f["sena_monto"] or 0)
    return filas


def actualizar_precios_futuros():
    st.divider()
    st.markdown("**🔄 Pasar los precios nuevos a los turnos ya agendados**")
    st.caption("Los turnos guardan el precio del momento en que se agendaron. Con este botón, los turnos "
               "**futuros** (reservados o confirmados) toman el precio actual de cada tratamiento, conservando "
               "su descuento. Los turnos pasados, completados o cancelados no se tocan.")
    resumen_precios_actualizados()
    filas = turnos_con_precio_viejo()
    if not filas:
        st.success("Todos los turnos futuros ya tienen los precios actuales.")
        return
    diferencia = sum(f["nuevo_total"] - f["total"] for f in filas)
    st.info(f"**{len(filas)} turno(s)** futuros tienen precios viejos. Con los precios actuales suman "
            f"**{money(diferencia)}** {'más' if diferencia >= 0 else 'menos'}.")
    with st.expander("Ver turnos afectados"):
        st.dataframe(pd.DataFrame([{
            "Fecha": naive(f["fecha_inicio"]).strftime("%d/%m %H:%M"),
            "Cliente": f["cliente"],
            "Tratamientos": f["servicios"],
            "Precio actual del turno": money(f["total"]),
            "Precio nuevo": money(f["nuevo_total"]),
            "Seña pagada": money(f["sena_monto"]) if f["sena_monto"] else "—",
        } for f in filas]), hide_index=True, width="stretch")
    if st.button(f"🔄 Actualizar precio de {len(filas)} turno(s) futuros", key="actualizar_precios_futuros"):
        con_sena = []
        with db.transaction() as cur:
            for f in filas:
                cur.execute("""UPDATE turno_tratamientos tt SET precio = tr.precio FROM tratamientos tr
                               WHERE tr.id = tt.tratamiento_id AND tt.turno_id = %s""", (f["id"],))
                lista = float(f["lista_nueva"])
                cur.execute("UPDATE turnos SET precio_lista = %s, total = %s, descuento_monto = %s WHERE id = %s",
                            (lista, f["nuevo_total"], (lista - f["nuevo_total"]) if f["descuento_porcentaje"] else None,
                             f["id"]))
                if f["sena_monto"]:
                    con_sena.append(f)
        invalidar()
        st.session_state["precios_actualizados_con_sena"] = [
            {"Fecha": naive(f["fecha_inicio"]).strftime("%d/%m %H:%M"), "Cliente": f["cliente"],
             "Precio viejo": money(f["total"]), "Precio nuevo": money(f["nuevo_total"]),
             "Seña pagada": money(f["sena_monto"]),
             "Falta de seña": money(max(0, sena_requerida(f["nuevo_total"]) - f["sena_monto"])),
             "Resta pagar": money(max(0, f["nuevo_total"] - f["sena_monto"]))} for f in con_sena]
        flash(f"Precios actualizados en {len(filas)} turno(s)")
        st.rerun()


def resumen_precios_actualizados():
    con_sena = st.session_state.pop("precios_actualizados_con_sena", None)
    if con_sena:
        st.warning(f"**{len(con_sena)} cliente(s) ya habían pagado seña con el precio viejo.** "
                   "Cobrales la diferencia cuando vengan:")
        st.dataframe(pd.DataFrame(con_sena), hide_index=True, width="stretch")


def pagina_marketing():
    st.title("📣 Marketing")
    st.caption("Segmentá tu base de clientes y enviá mensajes personalizados por WhatsApp con un clic. "
               "Solo se incluyen clientes que aceptan recibir promociones.")
    clientes = df_clientes()
    contactables = clientes[clientes["acepta_mensajes"].fillna(True).astype(bool) & clientes["telefono"].notna()]
    hoy = ahora()

    tab_seg, tab_origen = st.tabs(["🎯 Segmentos", "📈 Canales"])
    with tab_seg:
        segmentos = {
            "💤 Para reactivar": "Vinieron alguna vez, hace tiempo que no vuelven y no tienen turno agendado.",
            "🎂 Cumpleaños del mes": "Ideal para un beneficio especial: alta tasa de respuesta.",
            "🔁 Una sola visita": "Vinieron una vez y no volvieron: el momento clave para fidelizar.",
            "👑 Mejores clientes": "El 20% que más gasta. Cuidalos con beneficios exclusivos.",
            "🌱 Registrados sin turnos": "Están en la base pero nunca tuvieron un turno.",
        }
        segmento = st.radio("Segmento", list(segmentos), horizontal=True, label_visibility="collapsed")
        st.caption(segmentos[segmento])
        sin_proximo = contactables["proximo_turno"].isna()
        plantilla = "tpl_reactivacion"
        if segmento == "💤 Para reactivar":
            dias = st.slider("Días sin venir", 30, 365, 60, step=15)
            lista = contactables[sin_proximo & (contactables["dias_sin_venir"] >= dias)]
        elif segmento == "🎂 Cumpleaños del mes":
            lista = contactables[contactables["fecha_nacimiento"].dt.month == hoy.month]
            plantilla = "tpl_cumpleanos"
        elif segmento == "🔁 Una sola visita":
            lista = contactables[sin_proximo & (contactables["visitas"] == 1) & (contactables["dias_sin_venir"] >= 14)]
            plantilla = "tpl_segunda_visita"
        elif segmento == "👑 Mejores clientes":
            con_gasto = contactables[contactables["gastado"] > 0]
            umbral = con_gasto["gastado"].quantile(0.8) if not con_gasto.empty else 0
            lista = con_gasto[con_gasto["gastado"] >= umbral].sort_values("gastado", ascending=False)
        else:
            lista = contactables[contactables["visitas"] == 0]

        plantilla = st.selectbox("Mensaje", list(PLANTILLAS), index=list(PLANTILLAS).index(plantilla),
                                 format_func=PLANTILLAS.get)
        if lista.empty:
            st.info("No hay clientes en este segmento ahora mismo. 🎉")
        else:
            lista = lista.copy()
            lista["whatsapp"] = [
                link_wa(tel, mensaje(plantilla, nombre=nom, servicios=serv if isinstance(serv, str) else "tratamiento"))
                for tel, nom, serv in zip(lista["telefono"], lista["nombre"], lista["ultimo_servicio"])
            ]
            st.markdown(f"**{len(lista)} clientes**")
            encabezado = st.columns([3, 2, 1, 1.4, 1.6, 1.6])
            for col, titulo in zip(encabezado, ["Cliente", "Teléfono", "Visitas", "Gastado", "Última visita", ""]):
                col.caption(titulo)
            for _, c in lista.iterrows():
                fila = st.columns([3, 2, 1, 1.4, 1.6, 1.6], vertical_alignment="center")
                fila[0].markdown(c["cliente"])
                fila[1].markdown(c["telefono"] if isinstance(c["telefono"], str) else "—")
                fila[2].markdown(str(int(c["visitas"])))
                fila[3].markdown(money(c["gastado"]))
                fila[4].markdown(c["ultima_visita"].strftime("%d/%m/%Y") if pd.notna(c["ultima_visita"]) else "—")
                if c["whatsapp"]:
                    boton_wa(fila[5], "💬 WhatsApp", c["whatsapp"])
            st.download_button("⬇️ Descargar lista (CSV)",
                               lista[["nombre", "apellido", "telefono", "email", "visitas", "gastado"]]
                               .to_csv(index=False).encode("utf-8-sig"),
                               file_name="segmento_bella.csv", mime="text/csv")

    with tab_origen:
        if clientes["origen"].notna().any():
            por_origen = (clientes.assign(origen=clientes["origen"].fillna("Sin dato"))
                          .groupby("origen").agg(clientes=("id", "count"), facturado=("gastado", "sum"))
                          .sort_values("facturado", ascending=False))
            c1, c2 = st.columns(2)
            c1.markdown("**Clientes por canal**")
            c1.bar_chart(por_origen["clientes"], color="#5B7FE8", horizontal=True)
            c2.markdown("**Facturación por canal**")
            c2.bar_chart(por_origen["facturado"], color="#D6457A", horizontal=True)
            st.caption("Usá esto para decidir dónde invertir en publicidad: priorizá los canales que traen "
                       "clientes que **gastan más**, no solo los que traen más clientes.")
        else:
            st.info("Cargá el campo **¿Cómo nos conoció?** en la ficha de cada cliente para ver qué canales funcionan mejor.")



def pendientes():
    """Checklist calculada con los datos reales: (hecho, título, detalle)."""
    cfg = q_config()
    trats = [t for t in q_tratamientos() if t["activo"]]
    clientes = q_clientes()
    sin_precio = [t["nombre"] for t in trats if not t["precio"]]
    todos_60 = bool(trats) and all(t["duracion_min"] == 60 for t in trats)
    sin_origen = sum(1 for c in clientes if not c["origen"])
    sin_tel = sum(1 for c in clientes if not c["telefono"])
    sin_profesional = sum(1 for t in q_turnos() if t["estado"] in PENDIENTES and not t["profesional_id"])
    return [
        (sin_profesional == 0, "Asignar profesional a los turnos pendientes",
         f"{sin_profesional} turno(s) pendientes sin profesional. Abrilos desde la Agenda (filtro «Sin asignar») "
         "y elegí quién los atiende, así la app puede controlar las superposiciones."
         if sin_profesional else "Todos los turnos pendientes tienen profesional."),
        (bool(cfg["clave_hash"]), "Poner contraseña a la app",
         "Hoy cualquiera con el link ve clientes e historias clínicas. Configurala en ⚙️ Configuración → 🔒 Contraseña."),
        (False, "Proteger la base de datos",
         "El repositorio de GitHub es público y tiene la contraseña de la base en `db.py`. Pasalo a privado "
         "(GitHub → Settings → Change visibility) o mové la URL a un *secret* y cambiá la contraseña en Render."),
        (False, "Plan pago y backups en Render",
         "Las bases gratuitas de Render vencen a los 30 días y no tienen copias de seguridad. Con un plan pago "
         "(desde USD 7/mes) la base no vence y tiene backups diarios."),
        (False, "Cerrar el acceso a Firebase",
         "La base vieja de Firebase se puede leer sin contraseña. Ya está migrada: borrá los datos o cerrá las "
         "reglas de Firestore."),
        (not sin_precio, "Completar precios",
         f"Tratamientos sin precio: {', '.join(sin_precio)}." if sin_precio else "Todos tienen precio."),
        (not todos_60, "Ajustar duraciones de los tratamientos",
         "Todos duran 60 min (valor por defecto). Con la duración real, la agenda calcula bien el fin de cada turno."),
        (bool(cfg["datos_pago"]), "Cargar los datos para transferir la seña",
         "⚙️ Configuración → 🏪 Negocio y seña. Alias o CBU que se incluye en el mensaje de WhatsApp para pedir la seña."),
        (bool(cfg["link_resena"]), "Cargar el link de reseñas de Google",
         "⚙️ Configuración → 🏪 Negocio y seña. Se usa en el mensaje que se manda después de cada turno completado."),
        (bool([g for g in q_gastos() if g["activo"]]), "Cargar los gastos fijos del mes",
         "⚙️ Configuración → 💸 Gastos fijos. Con eso Inicio te muestra si la facturación del mes los cubre."),
        (bool(q_fechas()), "Cargar fechas especiales",
         "⚙️ Configuración → 🎉 Fechas especiales (hay un botón para cargar las fechas típicas)."),
        (sin_origen == 0, "Registrar cómo te conoció cada cliente",
         f"{sin_origen} clientes sin dato. Con eso sabés qué canal de publicidad te trae más facturación."),
        (sin_tel == 0, "Completar teléfonos", f"{sin_tel} clientes sin WhatsApp: no pueden recibir recordatorios."),
    ]


def pagina_instrucciones():
    st.title("📖 Instrucciones")
    st.caption("Cómo funciona la aplicación, qué información guarda y qué conviene hacer a continuación.")

    tab_uso, tab_datos, tab_pasos = st.tabs(["🧭 Cómo se usa", "🗄️ Qué se guarda", "🚀 Próximos pasos"])

    with tab_uso:
        st.markdown("""
### Rutina diaria recomendada
1. **Al abrir el día — 🏠 Inicio.** Mirá la agenda de hoy, los **⚠️ turnos sin seña** y mandá los
   **recordatorios para mañana** (botón 💬). Cuando el cliente confirme, tocá 👍 para marcarlo como *Confirmado*.
2. **Durante el día — 📅 Agenda.** Para agendar, **arrastrá sobre un horario libre** (o usá *➕ Nuevo turno*).
   Para reprogramar, **arrastrá el turno** a otro horario o estiralo para cambiar la duración.
   Haciendo **clic en un turno** ves el detalle, la seña, las alergias del cliente y podés editarlo:
   **agregar o quitar tratamientos** (el precio, el descuento y la duración se recalculan en el momento),
   cambiar fecha, hora o profesional. Con **🚫 Cancelar** el turno queda cancelado con el motivo anotado
   (no se borra; si hubo seña, queda registrada) y se puede volver atrás con **↩️ Reactivar**.
   **Profesionales:** cada turno se asigna a una profesional. Puede haber **varios turnos en el mismo horario**
   si los atienden profesionales distintas; la app solo avisa cuando la *misma* profesional queda con dos
   turnos a la vez, y te muestra quién está libre en ese horario. Arriba del calendario podés **filtrar por
   profesional** (si filtrás por una sola, los turnos nuevos se le asignan a ella) y **colorear por profesional**.
3. **Descuentos.** Al agendar, escribí el **porcentaje de descuento** que corresponda y el precio final se
   calcula solo (también podés ajustarlo a mano, por ejemplo para redondear). Se guardan el precio de lista,
   el porcentaje y el monto descontado. La seña se calcula sobre el precio **con** descuento.
4. **Seña.** Todos los turnos se señan con un porcentaje del precio final (50% por defecto; se cambia en
   *⚙️ Configuración → 🏪 Negocio y seña*):
   - Si ya la pagó al reservar, activá **"Ya pagó la seña"** en el formulario del turno.
   - Si no, el turno queda **⚠️ Sin seña**. Pedila con **💬 Pedir la seña por WhatsApp** (el mensaje incluye el
     monto y tus datos para transferir) y, cuando llegue el comprobante, abrí el turno y tocá **💰 Registrar seña**.
   - Se pueden registrar pagos parciales: el turno queda **🟠 Seña parcial** hasta completar el monto.
   - Al quedar señado, un turno *Reservado* pasa solo a **Confirmado**.
   - **Saldo a favor:** si alguien paga **más que el precio del turno**, lo que sobra queda como saldo a favor
     del cliente (se ve en el buscador con 💳 y en su ficha, con todos los movimientos). Ese saldo se usa como
     seña de otro turno (botón **💳 Usar saldo a favor** o al agendar) o se descuenta a mano desde la ficha.
     Al cancelar un turno señado se puede **pasar la seña a saldo a favor**.
   - En el calendario: ⚠️ sin seña (con borde rojo punteado), 🟠 parcial y 💰 señado.
5. **Después de atender** abrí el turno, tocá **✅ Completar** y registrá el cobro de lo que resta
   (monto y medio de pago) con **💵 Cobrar y completar**. Eso:
   - deja el cobro registrado en **💵 Facturación**,
   - suma el importe a la facturación,
   - agrega una entrada automática en la **historia clínica**,
   - habilita el mensaje de **pedido de reseña**.
6. **Al cerrar el día — 🏠 Inicio → Turnos pasados sin cerrar.** Marcá como *Completados* o *Ausentes*
   los turnos que hayan quedado abiertos, así los números son reales. Elegí el medio en **Cobro de lo que
   resta** para que los cobros queden registrados en Facturación.
7. **💵 Facturación.** Todos los cobros día por día (por defecto, los últimos 2 meses): quién pagó, cuánto,
   el motivo (seña, pago del turno o saldo a favor), el medio de pago, los tratamientos y la profesional.
   Con filtros, gráfico por día, totales por medio y descarga a CSV. Abajo aparecen los turnos completados
   sin cobro registrado para cargarlos.

### Estados de un turno
| Estado | Significado |
|---|---|
| 🔵 Reservado | Agendado, sin confirmar |
| 🟢 Confirmado | El cliente confirmó que viene |
| 🟣 Completado | Atendido: cuenta para facturación e historia clínica |
| 🔴 Ausente | No vino ni avisó: cuenta para el % de ausentismo |
| ⚪ Cancelado | Avisó que no viene (se oculta del calendario) |

### Secciones
- **👥 Clientes:** buscador, ficha con datos de contacto, visitas, gasto total, **historia clínica** y turnos.
- **💄 Tratamientos y profesionales:** precios y duraciones de los tratamientos (para dejar de ofrecer uno,
  desmarcá *Activo*; no se borra el historial). En la pestaña **👩‍⚕️ Profesionales** se cargan las personas
  que atienden, se **unifican** nombres duplicados y se ve lo facturado en el mes por cada una.
- **📣 Marketing:** listas listas para escribir por WhatsApp (clientes que no vuelven, cumpleaños, una sola visita,
  mejores clientes) con mensajes personalizados. En *📈 Canales* ves qué medio (Instagram, recomendación, etc.)
  trae clientes que más gastan.
- **⚙️ Configuración:** gastos fijos del mes, fechas especiales, nombre del negocio, porcentaje de seña, datos para
  transferir, textos de los mensajes de WhatsApp y contraseña de acceso.

### Gastos fijos y fechas especiales
- En **⚙️ Configuración → 💸 Gastos fijos** cargá lo que pagás todos los meses (alquiler, luz, sueldos, insumos
  fijos…). En **🏠 Inicio** vas a ver cuánto de eso cubre lo **facturado** en el mes (turnos completados), cuánto
  cubrirías con lo **agendado** y cuánto hay que facturar por día hábil para llegar.
- En **⚙️ Configuración → 🎉 Fechas especiales** cargá fechas como Navidad o el Día de la Madre. Cuando falten
  **60 días o menos**, **🏠 Inicio** te avisa y te propone una promoción con los tratamientos que **menos se
  hicieron** en los últimos 90 días, con el mensaje listo para copiar y mandar.

### Historia clínica
- **Antecedentes:** alergias, medicación, contraindicaciones, otros datos y fecha del consentimiento informado.
  Las alergias, la medicación y las contraindicaciones aparecen como **alerta amarilla** al agendar y al abrir un turno.
- **Entradas:** cada nota es un registro aparte con fecha y profesional. **No se pisan entre sí.**
  Cada turno completado agrega una entrada automática (💆); las notas escritas a mano llevan 📝.
- Se puede **descargar** la historia completa en un archivo de texto para imprimirla o enviarla.
""")

    with tab_datos:
        st.markdown("""
Todo se guarda en una base de datos **PostgreSQL en Render** (Virginia, EE. UU.). La aplicación no guarda nada
en el navegador ni en otros servicios.

| Dato | Qué incluye |
|---|---|
| **Clientes** | Nombre, apellido, WhatsApp, email, domicilio, edad o fecha de nacimiento, cómo te conoció, si acepta promociones y fecha de alta |
| **Historia clínica** | Antecedentes (alergias, medicación, contraindicaciones, otros, consentimiento) y entradas fechadas con autor |
| **Turnos** | Cliente, fecha y hora de inicio y fin, tratamientos, profesional, estado, precio de lista, **descuento** aplicado (porcentaje y monto), precio final, notas y **seña** (monto pagado, fecha y medio de pago) |
| **Tratamientos** | Nombre, precio, duración, descripción y si está activo |
| **Profesionales** | Nombre y si está activa |
| **Configuración** | Nombre del negocio, link de reseñas, porcentaje de seña, datos para transferir, plantillas de mensajes y contraseña (cifrada) |
| **Gastos fijos** | Concepto, monto mensual, si está activo y notas |
| **Pagos** | Cada cobro: fecha y hora, cliente, turno, monto, medio de pago y motivo (seña, pago del turno, saldo a favor) |
| **Saldo a favor** | Cada movimiento del saldo de un cliente: fecha, monto (+ ingreso / − uso), turno relacionado y motivo |
| **Fechas especiales** | Fecha, título, si se repite todos los años y notas |

**Qué *no* se guarda:** el cobro del saldo el día del turno (solo el precio final), comprobantes de pago,
fotos de antes/después y mensajes de WhatsApp (los mensajes se abren en tu WhatsApp y se envían desde ahí).
La app **registra** la seña, pero no la cobra: el pago se hace por fuera (transferencia, Mercado Pago, efectivo).

**Datos de origen:** los clientes y tratamientos se migraron de Firebase en octubre de 2026
(77 clientes, unificando 3 cargados dos veces, y 118 tratamientos). Los turnos de Firebase no se migraron.

**Datos sensibles:** la historia clínica es información de salud. En Argentina la Ley 25.326 de protección de
datos personales exige protegerla y usarla solo para la atención. Por eso conviene completar los pasos de
seguridad de la pestaña *🚀 Próximos pasos*.
""")

    with tab_pasos:
        items = pendientes()
        hechos = sum(1 for h, _, _ in items if h)
        st.progress(hechos / len(items), text=f"{hechos} de {len(items)} completados")
        for hecho, titulo, detalle in items:
            st.markdown(f"{'✅' if hecho else '⬜'} **{titulo}**  \n<span class='muted'>{detalle}</span>",
                        unsafe_allow_html=True)
        st.divider()
        st.markdown("""
### Mejoras que se pueden sumar
- **Recordatorios automáticos** por WhatsApp Business API, sin tener que tocar el botón.
- **Cobro de la seña con link de Mercado Pago**, que se marque como pagada sola al acreditarse.
- **Reserva online** para que los clientes elijan horario solos desde Instagram.
- **Agenda por cabina o aparato**, además de por profesional.
- **Horarios de trabajo por profesional**, para no ofrecer turnos cuando no está.
- **Fotos de antes y después** dentro de la historia clínica.
- **Usuarios individuales** para saber quién hizo cada cambio.
""")

def panel_gastos_fijos(df):
    """Cuánto de los gastos fijos del mes cubre lo facturado (turnos completados) y lo agendado."""
    gastos = [g for g in q_gastos() if g["activo"]]
    if not gastos:
        st.info("💸 Cargá tus **gastos fijos** en **⚙️ Configuración** para ver si la facturación del mes los cubre.")
        return
    hoy = ahora()
    total_gastos = sum(g["monto"] for g in gastos)
    mes_ini = pd.Timestamp(hoy.date()).replace(day=1)
    mes_fin = mes_ini + pd.offsets.MonthBegin(1)
    del_mes = df[(df["inicio"] >= mes_ini) & (df["inicio"] < mes_fin)]
    facturado = float(del_mes.loc[del_mes["estado"] == "completado", "total"].sum())
    agendado = float(del_mes.loc[del_mes["estado"].isin(PENDIENTES), "total"].sum())
    dias_mes = (mes_fin - mes_ini).days
    ritmo = facturado / hoy.day * dias_mes
    # Días hábiles (lunes a sábado) que quedan en el mes, contando hoy.
    habiles = sum(1 for d in pd.date_range(pd.Timestamp(hoy.date()), mes_fin - pd.Timedelta(days=1)) if d.weekday() < 6)
    falta = max(0.0, total_gastos - facturado)
    cubierto = facturado / total_gastos if total_gastos else 1.0
    con_agenda = (facturado + agendado) / total_gastos if total_gastos else 1.0

    with st.container(border=True):
        st.subheader(f"💸 Gastos fijos de {MESES[hoy.month - 1]}")
        st.progress(min(cubierto, 1.0),
                    text=f"Facturado {money(facturado)} de {money(total_gastos)} ({cubierto:.0%} cubierto)")
        if facturado >= total_gastos:
            st.success(f"🎉 **Gastos fijos cubiertos.** Lo facturado supera los gastos por {money(facturado - total_gastos)}.")
        elif facturado + agendado >= total_gastos:
            st.info(f"🟡 **Vas bien:** faltan {money(falta)}, y con los turnos agendados del mes llegarías al "
                    f"**{con_agenda:.0%}**. Asegurate de que se concreten (seña y recordatorio).")
        else:
            por_dia = falta / habiles if habiles else falta
            st.warning(f"🔴 **Faltan {money(falta)}** para cubrir los gastos fijos. Con lo agendado llegás al "
                       f"**{con_agenda:.0%}**. Hay que facturar unos **{money(por_dia)} por día hábil** en los "
                       f"{habiles} días que quedan. Ideas: reactivar clientes (📣 Marketing) o una promo de tratamientos "
                       "con poca salida.")
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Gastos fijos del mes", money(total_gastos))
        k2.metric("Facturado (completados)", money(facturado))
        k3.metric("Agendado (pendientes)", money(agendado))
        k4.metric("Proyección a este ritmo", money(ritmo),
                  help="Lo facturado hasta hoy llevado a todo el mes. Al principio del mes es poco confiable.")


def proximas_fechas_especiales(dias=60):
    """[(fecha, días que faltan, registro)] de las fechas especiales dentro de los próximos `dias`."""
    hoy = ahora().date()
    proximas = []
    for f in q_fechas():
        fecha = f["fecha"]
        if f["anual"]:
            try:
                fecha = fecha.replace(year=hoy.year)
            except ValueError:  # 29 de febrero en año no bisiesto
                fecha = fecha.replace(year=hoy.year, day=28)
            if fecha < hoy:
                try:
                    fecha = fecha.replace(year=hoy.year + 1)
                except ValueError:
                    fecha = fecha.replace(year=hoy.year + 1, day=28)
        faltan = (fecha - hoy).days
        if 0 <= faltan <= dias:
            proximas.append((fecha, faltan, f))
    return sorted(proximas, key=lambda x: x[0])


def tratamientos_menos_pedidos(df, cantidad=3):
    """Tratamientos activos con precio que menos se hicieron en los últimos 90 días: [(tratamiento, veces)]."""
    desde = pd.Timestamp(ahora().date()) - pd.Timedelta(days=90)
    recientes = df[(df["estado"] != "cancelado") & (df["inicio"] >= desde)]
    veces = (recientes["servicios"].dropna().str.split(r",\s*").explode().str.strip().str.lower().value_counts())
    candidatos = [t for t in q_tratamientos() if t["activo"] and t["precio"] > 0]
    ranking = sorted(candidatos, key=lambda t: (int(veces.get(t["nombre"].strip().lower(), 0)), -t["precio"]))
    return [(t, int(veces.get(t["nombre"].strip().lower(), 0))) for t in ranking[:cantidad]]


def panel_fechas_especiales(df):
    proximas = proximas_fechas_especiales()
    if not proximas:
        return
    sugeridos = tratamientos_menos_pedidos(df)
    negocio = q_config()["negocio"]
    with st.container(border=True):
        st.subheader("🎉 Fechas especiales en los próximos 60 días")
        for fecha, faltan, f in proximas:
            cuando = "¡es hoy!" if faltan == 0 else ("mañana" if faltan == 1 else f"faltan {faltan} días")
            lanzar = fecha - timedelta(days=21)
            lanzamiento = ("lanzala **ya**" if lanzar <= ahora().date()
                           else f"ideal lanzarla el **{lanzar:%d/%m}** (3 semanas antes)")
            with st.expander(f"**{f['titulo']}** · {fecha_larga(datetime.combine(fecha, datetime.min.time()))} "
                             f"({cuando})", expanded=faltan <= 30):
                if f["notas"]:
                    st.caption(f["notas"])
                if not sugeridos:
                    st.caption("Cargá precios en 💄 Tratamientos para recibir sugerencias de promociones.")
                    continue
                porcentaje = 20 if sugeridos[0][1] == 0 else 15
                nombres = [t["nombre"] for t, _ in sugeridos]
                lista = ", ".join(nombres[:-1]) + f" y {nombres[-1]}" if len(nombres) > 1 else nombres[0]
                st.markdown(f"💡 **Promo sugerida — {f['titulo']}: {porcentaje}% OFF en {lista}**  \n"
                            f"Son los tratamientos que menos salieron en los últimos 90 días; {lanzamiento}.")
                filas = [f"- {t['nombre']}: {money(t['precio'])} → **{money(aplicar_descuento(t['precio'], porcentaje))}** "
                         f"<span class='muted'>(se hizo {veces} {'vez' if veces == 1 else 'veces'})</span>"
                         for t, veces in sugeridos]
                st.markdown("\n".join(filas), unsafe_allow_html=True)
                st.caption("Mensaje listo para copiar (ícono de copiar a la derecha) y mandar por WhatsApp o Instagram:")
                st.code(f"✨ ¡Se viene {f['titulo']}! ✨\nEn {negocio} te esperamos con {porcentaje}% OFF en {lista} "
                        f"hasta el {fecha:%d/%m}. 💖\nReservá tu turno respondiendo este mensaje.",
                        language=None, wrap_lines=True)
                st.caption(f"Al agendar, cargá **{porcentaje}%** en *Descuento (%)*. Para elegir a quién mandarlo, "
                           "usá los segmentos de 📣 Marketing.")


FECHAS_SUGERIDAS = [
    ((2, 14), "San Valentín"), ((3, 8), "Día de la Mujer"), ((7, 20), "Día del Amigo"),
    ((9, 21), "Día de la Primavera"), ((12, 25), "Navidad"), ((12, 31), "Fin de año"),
]


def tercer_domingo(anio, mes):
    primero = date(anio, mes, 1)
    return primero + timedelta(days=(6 - primero.weekday()) % 7 + 14)


def config_gastos():
    st.caption("Cargá lo que pagás **todos los meses** (alquiler, servicios, sueldos, monotributo, insumos fijos…). "
               "En 🏠 Inicio vas a ver cuánto de eso cubre la facturación del mes. Desmarcá *Activo* para dejar de "
               "contar un gasto sin borrarlo.")
    original = pd.DataFrame(q_gastos(), columns=["id", "concepto", "monto", "activo", "notas"])
    editado = st.data_editor(
        original, num_rows="dynamic", hide_index=True, width="stretch", key="editor_gastos",
        column_config={
            "id": None,
            "concepto": st.column_config.TextColumn("Concepto", required=True, help="Ej.: Alquiler, Luz, Sueldos"),
            "monto": st.column_config.NumberColumn("Monto mensual", min_value=0, step=1000, format="$%.0f",
                                                   required=True),
            "activo": st.column_config.CheckboxColumn("Activo", default=True),
            "notas": st.column_config.TextColumn("Notas"),
        },
    )
    activos = editado[editado["activo"].fillna(True).astype(bool)]
    st.metric("Total de gastos fijos mensuales", money(pd.to_numeric(activos["monto"], errors="coerce").fillna(0).sum()))
    if st.button("💾 Guardar gastos", type="primary"):
        ids = set()
        with db.transaction() as cur:
            for _, g in editado.iterrows():
                concepto = g["concepto"].strip() if isinstance(g["concepto"], str) else ""
                if not concepto:
                    continue
                valores = (concepto, float(g["monto"]) if pd.notna(g["monto"]) else 0.0,
                           bool(g["activo"]) if pd.notna(g["activo"]) else True,
                           g["notas"].strip() if isinstance(g["notas"], str) and g["notas"].strip() else None)
                if pd.isna(g["id"]):
                    cur.execute("INSERT INTO gastos_fijos (concepto, monto, activo, notas) VALUES (%s, %s, %s, %s)",
                                valores)
                else:
                    ids.add(int(g["id"]))
                    cur.execute("UPDATE gastos_fijos SET concepto=%s, monto=%s, activo=%s, notas=%s WHERE id=%s",
                                (*valores, int(g["id"])))
            for borrado in set(original["id"].astype(int)) - ids:
                cur.execute("DELETE FROM gastos_fijos WHERE id = %s", (borrado,))
        invalidar()
        flash("Gastos fijos guardados")
        st.rerun()


def config_fechas():
    st.caption("Fechas importantes para tus clientes. Cuando falten 60 días o menos, 🏠 Inicio te avisa y te "
               "propone una promoción. Marcá **Todos los años** para las fechas fijas (Navidad); dejala sin marcar "
               "para las que cambian de día (Día de la Madre) o eventos puntuales.")
    original = pd.DataFrame(q_fechas(), columns=["id", "fecha", "titulo", "anual", "notas"])
    original["fecha"] = pd.to_datetime(original["fecha"])
    editado = st.data_editor(
        original, num_rows="dynamic", hide_index=True, width="stretch", key="editor_fechas",
        column_config={
            "id": None,
            "fecha": st.column_config.DateColumn("Fecha", format="DD/MM/YYYY", required=True),
            "titulo": st.column_config.TextColumn("Título", required=True, help="Ej.: Navidad, Día de la Madre"),
            "anual": st.column_config.CheckboxColumn("Todos los años", default=True),
            "notas": st.column_config.TextColumn("Notas / ideas"),
        },
    )
    c1, c2 = st.columns([1, 2])
    if c1.button("💾 Guardar fechas", type="primary", width="stretch"):
        ids = set()
        with db.transaction() as cur:
            for _, f in editado.iterrows():
                titulo = f["titulo"].strip() if isinstance(f["titulo"], str) else ""
                if not titulo or pd.isna(f["fecha"]):
                    continue
                valores = (pd.Timestamp(f["fecha"]).date(), titulo,
                           bool(f["anual"]) if pd.notna(f["anual"]) else True,
                           f["notas"].strip() if isinstance(f["notas"], str) and f["notas"].strip() else None)
                if pd.isna(f["id"]):
                    cur.execute("INSERT INTO fechas_especiales (fecha, titulo, anual, notas) VALUES (%s, %s, %s, %s)",
                                valores)
                else:
                    ids.add(int(f["id"]))
                    cur.execute("UPDATE fechas_especiales SET fecha=%s, titulo=%s, anual=%s, notas=%s WHERE id=%s",
                                (*valores, int(f["id"])))
            for borrado in set(original["id"].astype(int)) - ids:
                cur.execute("DELETE FROM fechas_especiales WHERE id = %s", (borrado,))
        invalidar()
        flash("Fechas especiales guardadas")
        st.rerun()
    if c2.button("✨ Cargar fechas típicas", width="stretch",
                 help="San Valentín, Día de la Mujer, Día del Amigo, Primavera, Navidad, Fin de año, "
                      "Día de la Madre y Día del Padre (las que no estén cargadas)."):
        hoy = ahora().date()
        existentes = {f["titulo"].strip().lower() for f in q_fechas()}
        nuevas = [(date(2000, m, d), titulo, True) for (m, d), titulo in FECHAS_SUGERIDAS]
        for mes, titulo in ((10, "Día de la Madre"), (6, "Día del Padre")):  # tercer domingo: cambia cada año
            proxima = tercer_domingo(hoy.year, mes)
            if proxima < hoy:
                proxima = tercer_domingo(hoy.year + 1, mes)
            nuevas.append((proxima, titulo, False))
        agregadas = 0
        with db.transaction() as cur:
            for fecha, titulo, anual in nuevas:
                if titulo.lower() not in existentes:
                    cur.execute("INSERT INTO fechas_especiales (fecha, titulo, anual, notas) VALUES (%s, %s, %s, %s)",
                                (fecha, titulo, anual, None if anual else "Cambia de día cada año: actualizala."))
                    agregadas += 1
        invalidar()
        flash(f"{agregadas} fecha(s) agregadas" if agregadas else "Las fechas típicas ya estaban cargadas")
        st.rerun()


def config_negocio():
    cfg = q_config()
    with st.form("config_negocio"):
        c1, c2 = st.columns(2)
        negocio = c1.text_input("Nombre del negocio", cfg["negocio"])
        resena = c2.text_input("Link para dejar reseña en Google", cfg["link_resena"], placeholder="https://g.page/r/…")
        st.markdown("**💰 Seña**")
        c1, c2 = st.columns([1, 3])
        porcentaje = c1.number_input("Porcentaje de seña (%)", 0, 100, int(porcentaje_sena()), step=5,
                                     help="Se calcula sobre el precio final del turno. 0 = no se pide seña.")
        datos_pago = c2.text_input("Datos para transferir la seña", cfg["datos_pago"],
                                   placeholder="Alias: bella.estetica.mp · Titular: … · CBU: …",
                                   help="Se incluye en el mensaje de WhatsApp para pedir la seña.")
        st.markdown("**💬 WhatsApp**")
        modos = list(MODOS_WHATSAPP)
        modo_wa = st.radio("Abrir los mensajes en", modos, format_func=MODOS_WHATSAPP.get,
                           index=modos.index(cfg.get("whatsapp_modo")) if cfg.get("whatsapp_modo") in modos else 0,
                           help="WhatsApp no permite que otra página reutilice una pestaña de WhatsApp Web ya "
                                "abierta. Con la app de escritorio instalada, cada mensaje se abre directo en el chat.")
        if st.form_submit_button("💾 Guardar", type="primary"):
            guardar_config({"negocio": negocio.strip() or "Bella", "link_resena": resena.strip(),
                            "sena_porcentaje": str(int(porcentaje)), "datos_pago": datos_pago.strip(),
                            "whatsapp_modo": modo_wa})
            st.cache_data.clear()
            flash("Configuración guardada")
            st.rerun()


def config_mensajes():
    cfg = q_config()
    with st.form("config_mensajes"):
        st.caption("Textos de los mensajes de WhatsApp. Variables disponibles: {nombre}, {negocio}, {fecha}, {hora}, "
                   "{servicios}, {sena}, {datos_pago}, {link_resena}")
        textos = {clave: st.text_area(titulo, cfg[clave], height=90) for clave, titulo in PLANTILLAS.items()}
        if st.form_submit_button("💾 Guardar mensajes", type="primary"):
            guardar_config(textos)
            st.cache_data.clear()
            flash("Mensajes guardados")
            st.rerun()


def config_contrasena():
    cfg = q_config()
    tiene_clave = bool(cfg["clave_hash"])
    if tiene_clave:
        st.success("La app está protegida con contraseña.")
    else:
        st.warning("La app **no tiene contraseña**: cualquiera con el link puede ver y modificar los datos.")
    with st.form("clave_acceso", clear_on_submit=True):
        actual = st.text_input("Contraseña actual", type="password") if tiene_clave else ""
        nueva = st.text_input("Nueva contraseña", type="password", help="Mínimo 8 caracteres.")
        repetir = st.text_input("Repetir nueva contraseña", type="password")
        c1, c2 = st.columns(2)
        guardar = c1.form_submit_button("💾 Guardar contraseña", type="primary", width="stretch")
        quitar = c2.form_submit_button("Quitar contraseña", width="stretch", disabled=not tiene_clave)
        if guardar or quitar:
            if tiene_clave and not clave_valida(actual, cfg["clave_hash"]):
                st.error("La contraseña actual no es correcta.")
            elif quitar:
                guardar_config({"clave_hash": ""})
                st.cache_data.clear()
                flash("Contraseña quitada", "🔓")
                st.rerun()
            elif len(nueva) < 8:
                st.error("La nueva contraseña debe tener al menos 8 caracteres.")
            elif nueva != repetir:
                st.error("Las contraseñas no coinciden.")
            else:
                guardar_config({"clave_hash": hash_clave(nueva)})
                st.cache_data.clear()
                ss.autenticado = True
                flash("Contraseña guardada", "🔒")
                st.rerun()
    st.caption("La contraseña se guarda cifrada. Si la olvidás, se puede borrar desde la base de datos "
               "(tabla `configuracion`, clave `clave_hash`).")


def pagina_configuracion():
    st.title("⚙️ Configuración")
    tabs = st.tabs(["💸 Gastos fijos", "🎉 Fechas especiales", "🏪 Negocio y seña", "✉️ Mensajes", "🔒 Contraseña"])
    for tab, seccion in zip(tabs, (config_gastos, config_fechas, config_negocio, config_mensajes, config_contrasena)):
        with tab:
            seccion()


@st.cache_data(ttl=60, show_spinner=False)
def q_pagos(desde, hasta):
    rows = db.fetch(
        """SELECT p.id, p.fecha, p.monto, p.medio, p.tipo, p.concepto, p.turno_id,
                  c.nombre || ' ' || c.apellido AS cliente, c.telefono, t.servicios, t.fecha_inicio AS turno,
                  t.estado AS estado_turno, COALESCE(pr.nombre, t.profesional) AS profesional
           FROM pagos p
           JOIN clientes c ON c.id = p.cliente_id
           LEFT JOIN turnos t ON t.id = p.turno_id
           LEFT JOIN profesionales pr ON pr.id = t.profesional_id
           WHERE p.fecha >= %s AND p.fecha < %s
           ORDER BY p.fecha DESC, p.id DESC""",
        (desde, hasta),
    )
    for r in rows:
        r["fecha"] = naive(r["fecha"])
        r["turno"] = naive(r["turno"])
        if r["turno_id"] is None:
            r["servicios"] = "(turno eliminado)"
        r["monto"] = float(r["monto"])
    return rows


def pagina_facturacion():
    st.title("💵 Facturación")
    st.caption("Cada cobro registrado, día por día: señas, pagos del turno y lo que quedó como saldo a favor. "
               "Los pagos hechos **con saldo a favor** se muestran, pero no suman al total cobrado porque no es "
               "plata nueva (ya se contó cuando ingresó).")
    hoy = ahora().date()
    c1, c2, c3, c4 = st.columns([1.6, 1.4, 1.4, 1.6])
    rango = c1.date_input("Período", (hoy - pd.DateOffset(months=2)).date(), format="DD/MM/YYYY",
                          max_value=hoy, key="fact_desde", help="Desde esta fecha hasta hoy")
    rango = rango if isinstance(rango, date) else hoy
    medios = c2.multiselect("Medio de pago", MEDIOS_PAGO + [USO_SALDO], placeholder="Todos")
    tipos = c3.multiselect("Tipo", list(TIPOS_PAGO), format_func=TIPOS_PAGO.get, placeholder="Todos")
    buscar = c4.text_input("Cliente", placeholder="Buscar por nombre")

    pagos = pd.DataFrame(q_pagos(datetime.combine(rango, datetime.min.time()),
                                 datetime.combine(hoy + timedelta(days=1), datetime.min.time())),
                         columns=["id", "fecha", "monto", "medio", "tipo", "concepto", "turno_id", "cliente",
                                  "telefono", "servicios", "turno", "estado_turno", "profesional"])
    if medios:
        pagos = pagos[pagos["medio"].isin(medios)]
    if tipos:
        pagos = pagos[pagos["tipo"].isin(tipos)]
    if buscar.strip():
        pagos = pagos[pagos["cliente"].str.contains(buscar.strip(), case=False, na=False)]

    if pagos.empty:
        st.info("No hay cobros registrados en el período elegido.")
    else:
        pagos["fecha"] = pd.to_datetime(pagos["fecha"])
        pagos["dia"] = pagos["fecha"].dt.normalize()
        pagos["concepto_pago"] = pagos["tipo"].map(lambda x: TIPOS_PAGO.get(x, x))
        pagos.loc[pagos["medio"] == USO_SALDO, "concepto_pago"] += " (con saldo a favor)"
        cobrados = pagos[pagos["medio"] != USO_SALDO]
        dias = max(1, (hoy - rango).days + 1)

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("Total cobrado", money(cobrados["monto"].sum()))
        k2.metric("Cobros", len(cobrados))
        k3.metric("Promedio por día", money(cobrados["monto"].sum() / dias))
        k4.metric("Señas", money(cobrados.loc[cobrados["tipo"] == "sena", "monto"].sum()))
        k5.metric("Pagos de turno", money(cobrados.loc[cobrados["tipo"] == "pago_turno", "monto"].sum()))
        por_medio = cobrados.groupby("medio")["monto"].sum().sort_values(ascending=False)
        st.markdown("**Por medio de pago:** " + " · ".join(f"{m} {money(v)}" for m, v in por_medio.items()))

        if not cobrados.empty:
            grafico = cobrados.pivot_table(index="dia", columns="medio", values="monto", aggfunc="sum", fill_value=0)
            st.bar_chart(grafico, y_label="$", x_label="Día", stack=True)

        st.download_button("⬇️ Descargar cobros (CSV)",
                           pagos[["fecha", "cliente", "concepto_pago", "servicios", "turno", "profesional", "medio",
                                  "monto"]].to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"facturacion_{rango:%Y%m%d}_{hoy:%Y%m%d}.csv", mime="text/csv")

        st.subheader("📆 Día por día")
        for i, (dia, del_dia) in enumerate(sorted(pagos.groupby("dia"), key=lambda x: x[0], reverse=True)):
            plata = del_dia[del_dia["medio"] != USO_SALDO]
            resumen = " · ".join(f"{m} {money(v)}" for m, v in plata.groupby("medio")["monto"].sum().items())
            with st.expander(f"**{fecha_larga(dia).capitalize()}** — {money(plata['monto'].sum())} "
                             f"({len(del_dia)} pago{'s' if len(del_dia) != 1 else ''})", expanded=i == 0):
                if resumen:
                    st.caption(resumen)
                st.dataframe(
                    del_dia[["fecha", "cliente", "concepto_pago", "servicios", "turno", "profesional", "medio",
                             "monto"]],
                    hide_index=True, width="stretch",
                    column_config={
                        "fecha": st.column_config.DatetimeColumn("Hora", format="HH:mm"),
                        "cliente": "Cliente", "concepto_pago": "Motivo", "servicios": "Tratamientos",
                        "turno": st.column_config.DatetimeColumn("Turno", format="DD/MM HH:mm"),
                        "profesional": "Profesional", "medio": "Medio",
                        "monto": st.column_config.NumberColumn("Monto", format="$%.0f"),
                    })

    # Turnos completados en el período con saldo pendiente: se pueden cobrar acá.
    df = df_turnos()
    pendientes_cobro = df[(df["estado"] == "completado") & (df["inicio"] >= pd.Timestamp(rango))
                          & (df["total"] - df["sena_monto"] > 0)].sort_values("inicio", ascending=False)
    if not pendientes_cobro.empty:
        st.divider()
        st.subheader(f"🧾 Turnos completados sin cobro registrado ({len(pendientes_cobro)})")
        st.caption("Turnos atendidos en el período a los que les falta registrar el cobro (por ejemplo, los "
                   "completados antes de que existiera el registro de pagos). Marcá los que quieras, elegí el medio "
                   "y el monto, y registralos: quedan con la fecha del turno.")
        tabla = pendientes_cobro[["id", "inicio", "cliente", "servicios", "total", "sena_monto"]].copy()
        tabla["cobrar"] = tabla["total"] - tabla["sena_monto"]
        tabla.insert(0, "elegir", False)
        tabla["medio"] = "Efectivo"
        editado = st.data_editor(
            tabla, hide_index=True, width="stretch", key="cobros_pendientes",
            disabled=["inicio", "cliente", "servicios", "total", "sena_monto"],
            column_config={
                "elegir": st.column_config.CheckboxColumn("✔"), "id": None,
                "inicio": st.column_config.DatetimeColumn("Turno", format="DD/MM/YYYY HH:mm"),
                "cliente": "Cliente", "servicios": "Tratamientos",
                "total": st.column_config.NumberColumn("Precio", format="$%.0f"),
                "sena_monto": st.column_config.NumberColumn("Ya pagó", format="$%.0f"),
                "cobrar": st.column_config.NumberColumn("A cobrar", min_value=0, step=500, format="$%.0f"),
                "medio": st.column_config.SelectboxColumn("Medio", options=MEDIOS_PAGO, required=True),
            })
        elegidos = editado[editado["elegir"] & (editado["cobrar"] > 0)]
        if st.button(f"💵 Registrar {len(elegidos)} cobro(s)", type="primary", disabled=elegidos.empty):
            with db.transaction() as cur:
                for _, fila in elegidos.iterrows():
                    aplicar_pago_sena(cur, int(fila["id"]), float(fila["cobrar"]), fila["medio"], "pago_turno",
                                      fecha_de_cobro(fila["inicio"]))
            invalidar()
            flash(f"{len(elegidos)} cobro(s) registrados", "💵")
            st.rerun()


# --------------------------------------------------------------------------- arranque

PAGINAS = {
    "🏠 Inicio": pagina_inicio,
    "📅 Agenda": pagina_agenda,
    "💵 Facturación": pagina_facturacion,
    "👥 Clientes": pagina_clientes,
    "💄 Tratamientos": pagina_tratamientos,
    "📣 Marketing": pagina_marketing,
    "📖 Instrucciones": pagina_instrucciones,
    "⚙️ Configuración": pagina_configuracion,
}

try:
    db.ensure_schema()
except db.DBError as e:
    st.title("✨ Bella")
    st.error(f"⚠️ {e}")
    with st.expander("¿Cómo lo soluciono?", expanded=True):
        st.markdown(
            "1. Entrá a **dashboard.render.com** → tu base PostgreSQL y verificá que esté *Available* "
            "(las bases gratuitas vencen a los 30 días y hay que actualizar el plan o crear otra).\n"
            "2. Copiá la **External Database URL** y cargala como `DATABASE_URL` en los *secrets* / "
            "variables de entorno del servicio donde corre la app.\n"
            "3. Si la app corre en Render, en la misma región que la base, podés usar la *Internal Database URL*."
        )
    if st.button("🔄 Reintentar"):
        st.rerun()
    st.stop()

if ss.get("pagina") not in PAGINAS:  # p. ej. una página que ya no existe
    ss.pop("pagina", None)

if "goto" in ss:
    pagina_destino, cliente_destino = ss.pop("goto")
    ss.pagina = pagina_destino
    if cliente_destino is not None:
        ss.cliente_sel = cliente_destino

for texto, icono in ss.pop("flash", []):
    st.toast(texto, icon=icono)

try:
    config = q_config()
except db.DBError:
    config = CONFIG_DEFAULT

if config["clave_hash"] and not ss.get("autenticado"):
    _, centro, _ = st.columns([1, 1.2, 1])
    with centro:
        st.title(f"✨ {config['negocio']}")
        with st.form("login"):
            clave = st.text_input("Contraseña", type="password")
            if st.form_submit_button("Ingresar", type="primary", width="stretch"):
                if clave_valida(clave, config["clave_hash"]):
                    ss.autenticado = True
                    st.rerun()
                st.error("Contraseña incorrecta.")
    st.stop()

with st.sidebar:
    st.markdown(f"## ✨ {config['negocio']}")
    pagina = st.radio("Menú", list(PAGINAS), key="pagina", label_visibility="collapsed")
    st.write("")
    if st.button("➕ Nuevo turno", type="primary", width="stretch", key="nuevo_turno_sidebar"):
        abrir_dialogo("nuevo")
    if st.button("🔄 Actualizar datos", width="stretch"):
        invalidar()
        st.rerun()
    if config["clave_hash"]:
        if st.button("🚪 Cerrar sesión", width="stretch"):
            ss.autenticado = False
            st.rerun()
    else:
        st.caption("⚠️ La app no tiene contraseña. Configurala en ⚙️ Configuración → 🔒 Contraseña.")

try:
    PAGINAS[pagina]()
    mostrar_dialogo_pendiente()
except db.DBError as e:
    st.error(f"⚠️ {e}")
