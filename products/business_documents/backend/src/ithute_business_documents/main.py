from fastapi import FastAPI


def create_app() -> FastAPI:
    return FastAPI(title="Business Documents", openapi_url=None)
