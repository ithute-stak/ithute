from fastapi import FastAPI


def create_app() -> FastAPI:
    return FastAPI(title="Customer Operations", openapi_url=None)
