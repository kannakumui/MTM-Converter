"""Run locally on loopback. Only a configured private preview binds externally."""

import os
import threading
import webbrowser

import uvicorn

if __name__ == "__main__":
    cloud = bool(os.getenv("MTM_PREVIEW_HOST"))
    port = int(os.getenv("MTM_PORT", "3000" if cloud else "8765"))
    if not cloud and not os.getenv("MTM_NO_BROWSER"):
        threading.Timer(1.8, webbrowser.open, args=(f"http://127.0.0.1:{port}/",)).start()
    uvicorn.run("mtm.server:app", host="0.0.0.0" if cloud else "127.0.0.1", port=port, access_log=False)
