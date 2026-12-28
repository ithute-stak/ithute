from fastapi import FastAPI


def create_app() -> FastAPI:
    return FastAPI(title="Hosting", openapi_url=None)
