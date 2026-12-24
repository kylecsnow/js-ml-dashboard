import argparse
import logging

import uvicorn

logging.basicConfig(level=logging.INFO)

if __name__ != "__main__":
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware

    from config import load_app_env
    from routers import (
        auth,
        chat,
        dataset_generator,
        meta,
        models,
        molecular,
        schemas,
        shap,
    )

    load_app_env()

    app = FastAPI()
    app.include_router(auth.router)
    app.include_router(chat.router)
    app.include_router(meta.router)
    app.include_router(models.router)
    app.include_router(shap.router)
    app.include_router(molecular.router)
    app.include_router(dataset_generator.router)
    app.include_router(schemas.router)

    # Add CORS middleware to allow requests from your Next.js frontend
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:8777"],
        # allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the FastAPI application.")
    parser.add_argument(
        "--port", type=int, default=8000, help="Port to run the FastAPI app on."
    )
    parser.add_argument(
        "--reload",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    uvicorn.run("main:app", host="0.0.0.0", port=args.port, reload=args.reload)
