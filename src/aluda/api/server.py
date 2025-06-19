from fastapi import FastAPI
import uvicorn

# Initialize FastAPI app
app = FastAPI(
    title="Aluda Code Generation API",
    description="API for triggering Aluda code generation and managing models.",
    version="0.1.0",
)

@app.get("/health")
async def health_check():
    """
    Health check endpoint to verify the API server is running.
    """
    return {"status": "ok", "message": "Aluda API server is running!"}

# You can add more endpoints here later, e.g., to trigger code generation,
# list models, etc. For example:
# @app.post("/generate-code")
# async def generate_code_endpoint(model_config: dict):
#     # This would call the main code generation logic
#     # For now, it's just a placeholder
#     return {"status": "success", "message": "Code generation triggered (placeholder)."}

def start_api_server(host: str = "127.0.0.1", port: int = 8000):
    """
    Starts the Uvicorn server for the FastAPI application.
    """
    print(f"Starting Aluda API server on http://{host}:{port}")
    uvicorn.run(app, host=host, port=port)

