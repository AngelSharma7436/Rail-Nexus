"""
Rail Nexus - Application Launcher
Starts the FastAPI backend server with Uvicorn.
Access the Control Room Dashboard at: http://localhost:8000
"""

import sys
import os
import uvicorn

# Ensure backend directory is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "backend")))

if __name__ == "__main__":
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    print("=" * 70)
    print("  RAIL NEXUS - AI Railway Maintenance Block Decision Support Engine")
    print("  High-Density Trunk Corridor (Delhi - Ghaziabad - Kanpur Central)")
    print("  Built for Indian Railways Hackathon Demonstration")
    print("=" * 70)
    print(f"  -> Starting server on: http://{host}:{port}")
    print(f"  -> Interactive API Docs: http://{host}:{port}/docs")
    print("=" * 70)

    uvicorn.run("app:app", host=host, port=port, reload=False)
