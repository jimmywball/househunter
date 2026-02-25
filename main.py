"""Entry point — run with: python main.py"""

import uvicorn
from househunter.config import settings

if __name__ == "__main__":
    uvicorn.run(
        "househunter.app:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=settings.app_debug,
        log_level="debug" if settings.app_debug else "info",
    )
