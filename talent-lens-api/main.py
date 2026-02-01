from fastapi import FastAPI

app = FastAPI(title="talent-lens-api")

@app.get("/")
def read_root():
    return {"message": "talent-lens-api with uv 🚀"}