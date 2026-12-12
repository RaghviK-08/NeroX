"""Entrypoint to launch the GridPulse Local City Brain server."""

from app.server import run_server

if __name__ == "__main__":
    run_server(host="127.0.0.1", port=8000)
