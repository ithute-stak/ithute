from fastapi import FastAPI


def create_app() -> FastAPI:
    return FastAPI(title="Hardware", openapi_url=None)
