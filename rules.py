from datetime import date, timedelta
from typing import List, Dict, Optional
from models import TransaccionInput, AlertaOutput


# ---------------------------------------------------------------------------
# Umbrales configurables
# ---------------------------------------------------------------------------
UMBRAL_FRACC_MIN = 8_000_000.0
UMBRAL_FRACC_MAX = 10_000_000.0
UMBRAL_FRACC_CANT = 5
UMBRAL_PROMEDIO_100MM = 100_000_000.0
UMBRAL_TRX_50MM = 50_000_000.0
UMBRAL_PAGO_PROV_USD = 50_000.0
UMBRAL_PCT_INGRESOS = 0.30
UMBRAL_ANTIGUEDAD_MESES = 6


# ---------------------------------------------------------------------------
# Utilidades con manejo de nulos
# ---------------------------------------------------------------------------
def _tiene_monto(trx: TransaccionInput) -> bool:
    return trx.Monto is not None


def _tiene_fecha(trx: TransaccionInput) -> bool:
    return trx.FechaPago is not None


def _tiene_monto_y_fecha(trx: TransaccionInput) -> bool:
    return trx.Monto is not None and trx.FechaPago is not None


def _filtrar_ultimo_mes(trxs: List[TransaccionInput]) -> List[TransaccionInput]:
    hoy = date.today()
    inicio = hoy - timedelta(days=30)
    return [
        t for t in trxs
        if t.FechaPago is not None and inicio <= t.FechaPago <= hoy
    ]


def _con_monto(trxs: List[TransaccionInput]) -> List[TransaccionInput]:
    return [t for t in trxs if t.Monto is not None]


def _promedio_monto(trxs: List[TransaccionInput]) -> float:
    validas = _con_monto(trxs)
    if not validas:
        return 0.0
    return sum(t.Monto for t in validas) / len(validas)


def _fmt(monto: Optional[float]) -> str:
    if monto is None:
        return "$N/A"
    return f"${monto:,.0f}"


def _nombre(trx: TransaccionInput) -> str:
    return trx.NombreContraparte or "N/A"


def _nit(trx: TransaccionInput) -> str:
    return trx.Nit or "N/A"


def _agrupar_por_nit(
    transacciones: List[TransaccionInput],
) -> Dict[str, List[TransaccionInput]]:
    grupos: Dict[str, List[TransaccionInput]] = {}
    for t in transacciones:
        if t.Nit is None:
            continue
        grupos.setdefault(t.Nit, []).append(t)
    return grupos


def _alerta(trx: TransaccionInput, codigo: int, mensaje: str) -> AlertaOutput:
    return AlertaOutput(
        idTransaccion=trx.Id if trx.Id is not None else -1,
        codigoRegla=codigo,
        mensaje=mensaje,
    )


def _alertas_grupo(
    grupo: List[TransaccionInput], codigo: int, mensaje: str
) -> List[AlertaOutput]:
    return [_alerta(t, codigo, mensaje) for t in grupo if t.Id is not None]


def _es_actividad_alto_riesgo(valor: Optional[str]) -> bool:
    if valor is None:
        return False
    return valor.strip().lower() in ("sí", "si", "yes")


def _antiguedad_meses(trx: TransaccionInput) -> Optional[float]:
    if trx.Antiguedad is None:
        return None
    try:
        return float(trx.Antiguedad)
    except (ValueError, TypeError):
        return None


def _tipo_contraparte(trx: TransaccionInput) -> Optional[str]:
    if trx.TipoContraparte is None:
        return None
    return trx.TipoContraparte.strip().lower()


# ---------------------------------------------------------------------------
# Motor principal
# ---------------------------------------------------------------------------
def ejecutar_reglas(transacciones: List[TransaccionInput]) -> List[AlertaOutput]:
    alertas: List[AlertaOutput] = []

    clientes = [t for t in transacciones if _tipo_contraparte(t) == "cliente"]
    proveedores = [t for t in transacciones if _tipo_contraparte(t) == "proveedor"]

    grupos_cli = _agrupar_por_nit(clientes)
    grupos_prov = _agrupar_por_nit(proveedores)

    avg_cant_cli = len(clientes) / max(len(grupos_cli), 1)
    avg_cant_prov = len(proveedores) / max(len(grupos_prov), 1)

    for nit, grupo in grupos_cli.items():
        trx_con_monto = _con_monto(grupo)
        avg_monto = _promedio_monto(grupo)
        alertas.extend(regla_01(grupo))
        alertas.extend(regla_02(grupo))
        alertas.extend(regla_03(grupo))
        alertas.extend(regla_04(grupo, avg_monto))
        alertas.extend(regla_05(grupo, avg_monto))
        alertas.extend(regla_06(grupo, avg_cant_cli))
        alertas.extend(regla_10(grupo))
        alertas.extend(regla_11(grupo, avg_monto, avg_cant_cli))
        alertas.extend(regla_12(grupo))
        alertas.extend(regla_13(grupo))
        alertas.extend(regla_14(grupo))

    for nit, grupo in grupos_prov.items():
        avg_monto = _promedio_monto(grupo)
        alertas.extend(regla_07(grupo, avg_monto))
        alertas.extend(regla_08(grupo))
        alertas.extend(regla_09(grupo, avg_monto))
        alertas.extend(regla_15(grupo))
        alertas.extend(regla_16(grupo))
        alertas.extend(regla_17(grupo))

    return alertas


# ===========================================================================
# REGLAS DE CLIENTES
# ===========================================================================


def regla_01(grupo: List[TransaccionInput]) -> List[AlertaOutput]:
    """
    Fraccionamiento Clientes:
    Más de 5 operaciones con monto entre $8MM y $10MM en el último mes.
    Ignora registros sin Monto o sin FechaPago.
    """
    trx_mes = _filtrar_ultimo_mes(grupo)
    fraccionadas = [
        t for t in trx_mes
        if t.Monto is not None and UMBRAL_FRACC_MIN <= t.Monto <= UMBRAL_FRACC_MAX
    ]
    if len(fraccionadas) <= UMBRAL_FRACC_CANT:
        return []

    msg = (
        f"El cliente {_nombre(grupo[0])} identificado con número {_nit(grupo[0])} "
        f"ha realizado {len(fraccionadas)} operaciones entre "
        f"{_fmt(UMBRAL_FRACC_MIN)} y {_fmt(UMBRAL_FRACC_MAX)} durante el último mes."
    )
    return _alertas_grupo(grupo, 1, msg)


def regla_02(grupo: List[TransaccionInput]) -> List[AlertaOutput]:
    """
    Promedio Pagos > $100MM:
    El promedio de las operaciones del último mes supera $100MM.
    Ignora registros sin Monto o sin FechaPago.
    """
    trx_mes = _filtrar_ultimo_mes(grupo)
    trx_validas = _con_monto(trx_mes)
    if not trx_validas:
        return []

    promedio = sum(t.Monto for t in trx_validas) / len(trx_validas)
    if promedio <= UMBRAL_PROMEDIO_100MM:
        return []

    msg = (
        f"El cliente {_nombre(grupo[0])} identificado con número {_nit(grupo[0])} "
        f"ha realizado operaciones que superan un promedio de "
        f"{_fmt(UMBRAL_PROMEDIO_100MM)} en el último mes "
        f"(promedio: {_fmt(promedio)})."
    )
    return _alertas_grupo(grupo, 2, msg)


def regla_03(grupo: List[TransaccionInput]) -> List[AlertaOutput]:
    """
    Transacción > $50MM:
    Cada transacción individual cuyo monto supere $50MM.
    Ignora registros sin Monto.
    """
    alertas = []
    for trx in grupo:
        if trx.Monto is None:
            continue
        if trx.Monto > UMBRAL_TRX_50MM:
            msg = (
                f"El cliente {_nombre(trx)} identificado con número {_nit(trx)} "
                f"ha realizado una operación por {_fmt(trx.Monto)} "
                f"el día {trx.FechaPago}, mayor a {_fmt(UMBRAL_TRX_50MM)}."
            )
            alertas.append(_alerta(trx, 3, msg))
    return alertas


def regla_04(
    grupo: List[TransaccionInput], promedio_segmento: float
) -> List[AlertaOutput]:
    """
    Monto Transacción > Segmento:
    Cada transacción cuyo monto supere el promedio del grupo NIT.
    Ignora registros sin Monto.
    """
    alertas = []
    for trx in grupo:
        if trx.Monto is None:
            continue
        if trx.Monto > promedio_segmento:
            msg = (
                f"El cliente {_nombre(trx)} identificado con número {_nit(trx)} "
                f"ha realizado una transacción por {_fmt(trx.Monto)} cuyo valor supera "
                f"el promedio del segmento ({_fmt(promedio_segmento)}). "
                f"Fecha de operación: {trx.FechaPago}."
            )
            alertas.append(_alerta(trx, 4, msg))
    return alertas


def regla_05(
    grupo: List[TransaccionInput], promedio_segmento: float
) -> List[AlertaOutput]:
    """
    Monto Mensual > Segmento:
    El valor acumulado en el último mes supera el promedio del segmento.
    Ignora registros sin Monto o sin FechaPago.
    """
    trx_mes = _filtrar_ultimo_mes(grupo)
    trx_validas = _con_monto(trx_mes)
    if not trx_validas:
        return []

    acumulado = sum(t.Monto for t in trx_validas)
    if acumulado <= promedio_segmento:
        return []

    msg = (
        f"El cliente {_nombre(grupo[0])} identificado con número {_nit(grupo[0])} "
        f"ha realizado transacciones cuyo valor acumulado en el mes "
        f"({_fmt(acumulado)}) supera el promedio del segmento ({_fmt(promedio_segmento)})."
    )
    return _alertas_grupo(grupo, 5, msg)


def regla_06(
    grupo: List[TransaccionInput], promedio_cantidad_segmento: float
) -> List[AlertaOutput]:
    """
    Cantidad TRX > Segmento:
    Cantidad de transacciones en el último mes supera el promedio por NIT.
    Ignora registros sin FechaPago.
    """
    trx_mes = _filtrar_ultimo_mes(grupo)
    cantidad = len(trx_mes)
    if cantidad <= promedio_cantidad_segmento:
        return []

    msg = (
        f"El cliente {_nombre(grupo[0])} identificado con número {_nit(grupo[0])} "
        f"ha realizado {cantidad} transacciones en el mes, superando "
        f"el promedio del segmento ({promedio_cantidad_segmento:.1f})."
    )
    return _alertas_grupo(grupo, 6, msg)


def regla_10(grupo: List[TransaccionInput]) -> List[AlertaOutput]:
    """
    TRX que representen más del 30% de los ingresos:
    Ignora registros sin Monto o sin IngresosMensuales (o IngresosMensuales <= 0).
    """
    alertas = []
    for trx in grupo:
        if trx.Monto is None or trx.IngresosMensuales is None:
            continue
        if trx.IngresosMensuales <= 0:
            continue
        porcentaje = trx.Monto / trx.IngresosMensuales
        if porcentaje > UMBRAL_PCT_INGRESOS:
            msg = (
                f"El cliente {_nombre(trx)} identificado con número {_nit(trx)} "
                f"ha realizado una operación por {_fmt(trx.Monto)}, "
                f"lo que representa el {porcentaje:.1%} de sus ingresos mensuales "
                f"({_fmt(trx.IngresosMensuales)}), superando el umbral del "
                f"{UMBRAL_PCT_INGRESOS:.0%}. Fecha de operación: {trx.FechaPago}."
            )
            alertas.append(_alerta(trx, 10, msg))
    return alertas


def regla_11(
    grupo: List[TransaccionInput],
    promedio_monto_segmento: float,
    promedio_cantidad_segmento: float,
) -> List[AlertaOutput]:
    """
    TXR Superen frecuencia y monto del promedio del segmento:
    Ambas condiciones deben cumplirse. Ignora registros sin Monto o sin FechaPago.
    """
    trx_mes = _filtrar_ultimo_mes(grupo)
    trx_validas = _con_monto(trx_mes)
    cantidad = len(trx_mes)
    acumulado = sum(t.Monto for t in trx_validas)

    supera_frecuencia = cantidad > promedio_cantidad_segmento
    supera_monto = acumulado > promedio_monto_segmento

    if not (supera_frecuencia and supera_monto):
        return []

    msg = (
        f"El cliente {_nombre(grupo[0])} identificado con número {_nit(grupo[0])} "
        f"ha realizado {cantidad} operaciones (promedio segmento: "
        f"{promedio_cantidad_segmento:.1f}) por un acumulado de {_fmt(acumulado)} "
        f"(promedio segmento: {_fmt(promedio_monto_segmento)}), "
        f"superando frecuencia y monto del promedio del segmento."
    )
    return _alertas_grupo(grupo, 11, msg)


def regla_12(grupo: List[TransaccionInput]) -> List[AlertaOutput]:
    """
    Actividades económicas de Alto riesgo:
    Ignora registros sin ActividadAltoRiesgo.
    """
    alertas = []
    for trx in grupo:
        if _es_actividad_alto_riesgo(trx.ActividadAltoRiesgo):
            msg = (
                f"El cliente {_nombre(trx)} identificado con número {_nit(trx)} "
                f"desarrolla una Actividad Económica catalogada como de Alto Riesgo. "
                f"Ha realizado una operación por {_fmt(trx.Monto)} "
                f"el día {trx.FechaPago}."
            )
            alertas.append(_alerta(trx, 12, msg))
    return alertas


def regla_13(grupo: List[TransaccionInput]) -> List[AlertaOutput]:
    """
    TRX Jurisdicciones de Alto Riesgo:
    Pendiente — no se cuenta con campo de jurisdicción en el JSON.
    """
    return []


def regla_14(grupo: List[TransaccionInput]) -> List[AlertaOutput]:
    """
    Antigüedad del cliente:
    Menor a 6 meses. Ignora registros sin Antiguedad o no numérica.
    """
    alertas = []
    for trx in grupo:
        meses = _antiguedad_meses(trx)
        if meses is None:
            continue
        if meses < UMBRAL_ANTIGUEDAD_MESES:
            msg = (
                f"El cliente {_nombre(trx)} identificado con número {_nit(trx)} "
                f"ha realizado una operación por {_fmt(trx.Monto)}. "
                f"Presenta posible incumplimiento de antigüedad "
                f"(antigüedad: {meses:.0f} meses, mínimo requerido: "
                f"{UMBRAL_ANTIGUEDAD_MESES} meses). "
                f"Fecha de operación: {trx.FechaPago}."
            )
            alertas.append(_alerta(trx, 14, msg))
    return alertas


# ===========================================================================
# REGLAS DE PROVEEDORES
# ===========================================================================


def regla_07(
    grupo: List[TransaccionInput], promedio_segmento: float
) -> List[AlertaOutput]:
    """
    Pago Proveedores > Segmento:
    Ignora registros sin Monto.
    """
    alertas = []
    for trx in grupo:
        if trx.Monto is None:
            continue
        if trx.Monto > promedio_segmento:
            msg = (
                f"El proveedor {_nombre(trx)} identificado con número {_nit(trx)} "
                f"ha realizado una operación por {_fmt(trx.Monto)}, valor mayor "
                f"al promedio del segmento ({_fmt(promedio_segmento)}). "
                f"Fecha de operación: {trx.FechaPago}."
            )
            alertas.append(_alerta(trx, 7, msg))
    return alertas


def regla_08(grupo: List[TransaccionInput]) -> List[AlertaOutput]:
    """
    Pagos a Proveedor > USD 50.000 mes:
    Solo registros con Moneda = "USD". Ignora sin Monto, sin Moneda o sin FechaPago.
    """
    trx_mes = _filtrar_ultimo_mes(grupo)
    trx_usd = [
        t for t in trx_mes
        if t.Moneda is not None and t.Monto is not None
        and t.Moneda.strip().upper() == "USD"
    ]
    if not trx_usd:
        return []

    acumulado = sum(t.Monto for t in trx_usd)
    if acumulado <= UMBRAL_PAGO_PROV_USD:
        return []

    msg = (
        f"El proveedor {_nombre(grupo[0])} identificado con número {_nit(grupo[0])} "
        f"ha realizado operaciones en USD que superan los "
        f"USD{UMBRAL_PAGO_PROV_USD:,.0f} al mes (acumulado: USD{acumulado:,.0f})."
    )
    return _alertas_grupo(grupo, 8, msg)


def regla_09(
    grupo: List[TransaccionInput], promedio_segmento: float
) -> List[AlertaOutput]:
    """
    Promedio pagos a proveedor mensual > Segmento:
    Ignora registros sin Monto o sin FechaPago.
    """
    trx_mes = _filtrar_ultimo_mes(grupo)
    trx_validas = _con_monto(trx_mes)
    if not trx_validas:
        return []

    promedio_mes = sum(t.Monto for t in trx_validas) / len(trx_validas)
    if promedio_mes <= promedio_segmento:
        return []

    msg = (
        f"El proveedor {_nombre(grupo[0])} identificado con número {_nit(grupo[0])} "
        f"ha realizado operaciones cuyo valor promedio mensual "
        f"({_fmt(promedio_mes)}) supera el promedio del segmento "
        f"({_fmt(promedio_segmento)})."
    )
    return _alertas_grupo(grupo, 9, msg)


def regla_15(grupo: List[TransaccionInput]) -> List[AlertaOutput]:
    """
    Pago proveedores > 30% de los ingresos:
    Ignora registros sin Monto o sin IngresosMensuales (o <= 0).
    """
    alertas = []
    for trx in grupo:
        if trx.Monto is None or trx.IngresosMensuales is None:
            continue
        if trx.IngresosMensuales <= 0:
            continue
        porcentaje = trx.Monto / trx.IngresosMensuales
        if porcentaje > UMBRAL_PCT_INGRESOS:
            msg = (
                f"El proveedor {_nombre(trx)} identificado con número {_nit(trx)} "
                f"ha realizado una operación por {_fmt(trx.Monto)}, "
                f"lo que representa el {porcentaje:.1%} de los ingresos "
                f"({_fmt(trx.IngresosMensuales)}), superando el umbral del "
                f"{UMBRAL_PCT_INGRESOS:.0%}. Fecha de operación: {trx.FechaPago}."
            )
            alertas.append(_alerta(trx, 15, msg))
    return alertas


def regla_16(grupo: List[TransaccionInput]) -> List[AlertaOutput]:
    """
    Antigüedad de proveedores:
    Menor a 6 meses. Ignora registros sin Antiguedad o no numérica.
    """
    alertas = []
    for trx in grupo:
        meses = _antiguedad_meses(trx)
        if meses is None:
            continue
        if meses < UMBRAL_ANTIGUEDAD_MESES:
            msg = (
                f"El proveedor {_nombre(trx)} identificado con número {_nit(trx)} "
                f"ha realizado una operación por {_fmt(trx.Monto)}. "
                f"Presenta posible incumplimiento de antigüedad "
                f"(antigüedad: {meses:.0f} meses, mínimo requerido: "
                f"{UMBRAL_ANTIGUEDAD_MESES} meses). "
                f"Fecha de operación: {trx.FechaPago}."
            )
            alertas.append(_alerta(trx, 16, msg))
    return alertas


def regla_17(grupo: List[TransaccionInput]) -> List[AlertaOutput]:
    """
    Proveedores con actividad económica de alto riesgo:
    Ignora registros sin ActividadAltoRiesgo.
    """
    alertas = []
    for trx in grupo:
        if _es_actividad_alto_riesgo(trx.ActividadAltoRiesgo):
            msg = (
                f"El proveedor {_nombre(trx)} identificado con número {_nit(trx)} "
                f"desarrolla una Actividad Económica catalogada como de Alto Riesgo. "
                f"Ha realizado una operación por {_fmt(trx.Monto)} "
                f"el día {trx.FechaPago}."
            )
            alertas.append(_alerta(trx, 17, msg))
    return alertas


# ===========================================================================
# REGLA GENERAL
# ===========================================================================


def regla_18() -> List[AlertaOutput]:
    """
    Requerimiento de Autoridades Competentes:
    Pendiente — se activa manualmente, no por datos transaccionales.
    """
    return []