"""Render entrypoint: uvicorn app for the LaunchDesk FastAPI backend."""
import os

import uvicorn

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, proxy_headers=True)
