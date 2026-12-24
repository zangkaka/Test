"""Root FastAPI entrypoint for Vercel Serverless deployment and local `uvicorn main:app`."""

from fastapi import FastAPI  # noqa: F401
from backend.main import app

__all__ = ["app"]
