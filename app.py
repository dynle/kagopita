"""Vercel's FastAPI entrypoint."""

from database.cloud import CloudStore
from web.app import create_app

app = create_app(cloud=CloudStore.from_env(), vercel=True)
