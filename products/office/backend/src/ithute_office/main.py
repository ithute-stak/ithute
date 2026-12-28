from fastapi import FastAPI


def create_app() -> FastAPI:
    return FastAPI(title="Office", openapi_url=None)
