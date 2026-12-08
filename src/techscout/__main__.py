import uvicorn

from techscout.config import get_settings

if __name__ == "__main__":
    uvicorn.run(
        "techscout.app:create_app",
        factory=True,
        host="0.0.0.0",
        port=get_settings().port,
        access_log=False,
    )
