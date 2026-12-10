from fastapi import FastAPI

app = FastAPI(title="Internship Hunter AI", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
