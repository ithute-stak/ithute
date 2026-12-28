from fastapi import FastAPI


def create_app() -> FastAPI:
    return FastAPI(title="Security", openapi_url=None)
