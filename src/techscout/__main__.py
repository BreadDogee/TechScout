import logging
import uvicorn
from techscout.config import get_settings

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    uvicorn.run(
        "techscout.app:create_app", factory=True, host="0.0.0.0", port=get_settings().port,
        access_log=False, timeout_graceful_shutdown=30,
    )
