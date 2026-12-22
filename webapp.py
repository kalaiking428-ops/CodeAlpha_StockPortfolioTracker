"""Uvicorn entrypoint for EquiTrack AI Stock Portfolio Website (port 8004)."""

import uvicorn

if __name__ == "__main__":
    uvicorn.run("web.server:app", host="127.0.0.1", port=8004, reload=False)
