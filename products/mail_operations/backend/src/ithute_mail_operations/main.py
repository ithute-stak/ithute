from fastapi import FastAPI


def create_app() -> FastAPI:
    return FastAPI(title="Mail Operations", openapi_url=None)
