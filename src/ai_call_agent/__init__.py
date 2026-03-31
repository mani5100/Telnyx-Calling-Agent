import uvicorn


def main() -> None:
    uvicorn.run("ai_call_agent.main:app", host="0.0.0.0", port=8000, reload=True)
