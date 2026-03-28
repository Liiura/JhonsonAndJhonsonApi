from fastapi import FastAPI, HTTPException, Request
from typing import List
from fastapi.responses import JSONResponse
from models import TransaccionInput, RespuestaReglas
from rules import ejecutar_reglas
API_KEY = "78975493-1f0f-4840-9d50-c2a5ba5ccedf"
app = FastAPI(
    title="API Validación de Reglas SARLAFT",
    description="Evalúa transacciones contra reglas de prevención LA/FT y genera alertas.",
    version="1.0.0",
)

@app.middleware("http")
async def verify_api_key(request: Request, call_next):
    api_key = request.headers.get("x-api-key")
    if api_key != API_KEY:
        return JSONResponse(
            status_code=401,
            content={"detail": "Acceso no autorizado. API Key inválida."}
        )
    response = await call_next(request)
    return response

@app.post("/api/validar-reglas", response_model=RespuestaReglas)
def validar_reglas(transacciones: List[TransaccionInput]):
    if not transacciones:
        raise HTTPException(status_code=400, detail="La lista de transacciones no puede estar vacía.")

    alertas = ejecutar_reglas(transacciones)

    return RespuestaReglas(
        totalAlertas=len(alertas),
        alertas=alertas,
    )


@app.get("/api/health")
def health_check():
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)