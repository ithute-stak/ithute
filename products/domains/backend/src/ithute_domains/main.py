from fastapi import FastAPI


def create_app() -> FastAPI:
    return FastAPI(title="Domains", openapi_url=None)
