from pydantic import BaseModel
from datetime import date
from typing import List, Optional


class TransaccionInput(BaseModel):
    NombreContraparte: Optional[str] = None
    TipoContraparte: Optional[str] = None
    Monto: Optional[float] = None
    Moneda: Optional[str] = None
    FechaPago: Optional[date] = None
    Nit: Optional[str] = None
    Antiguedad: Optional[str] = None  # en meses
    IngresosMensuales: Optional[float] = None
    ActividadAltoRiesgo: Optional[str] = None
    Id: Optional[int] = None


class AlertaOutput(BaseModel):
    idTransaccion: int
    codigoRegla: int
    mensaje: str


class RespuestaReglas(BaseModel):
    totalAlertas: int
    alertas: List[AlertaOutput]