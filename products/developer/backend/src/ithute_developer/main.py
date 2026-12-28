from fastapi import FastAPI


def create_app() -> FastAPI:
    return FastAPI(title="Developer", openapi_url=None)
