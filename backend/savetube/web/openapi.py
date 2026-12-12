"""Print the /api OpenAPI schema as JSON, the input of the frontend's generated types."""

import json
from typing import Any

from fastapi import FastAPI

from savetube.web import api


def schema() -> dict[str, Any]:
    # The router alone: create_app needs the web settings, and its other routes
    # stay out of the schema.
    app = FastAPI(title="savetube")
    app.include_router(api.router)
    return app.openapi()


if __name__ == "__main__":
    print(json.dumps(schema(), indent=2))
