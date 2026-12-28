from fastapi import FastAPI


def create_app() -> FastAPI:
    return FastAPI(title="Identity", openapi_url=None)
