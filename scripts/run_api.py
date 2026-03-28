import os
import sys

import uvicorn

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.config.settings import validate_runtime_config
from app.storage.database import init_db


def run():
    validate_runtime_config(require_openrouter=False)
    init_db()
    uvicorn.run(
        "app.api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
    )


if __name__ == "__main__":
    run()
