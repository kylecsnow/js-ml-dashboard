# js-ml-dashboard

[![Tests](https://github.com/kylecsnow/js-ml-dashboard/actions/workflows/tests.yml/badge.svg)](https://github.com/kylecsnow/js-ml-dashboard/actions/workflows/tests.yml)
[![Backend coverage](https://img.shields.io/codecov/c/github/kylecsnow/js-ml-dashboard?flag=backend&label=backend%20coverage)](https://codecov.io/gh/kylecsnow/js-ml-dashboard)

This repository contains the code for a collection of Machine Learning tools - primarily a set of quick data visualizations useful for EDA and model explainability when training ML models on tabular datasets. This is a Next.js web application, using a frontend built with React/Typescript and a backend built with FastAPI/Python. You can run the app locally, or access it live on my personal website [kylecsnow.com](https://kylecsnow.com), where it has been deployed as a containerized application using Docker and AWS.

## Getting Started

### Frontend

cd into the `frontend` directory, then follow the steps below:

Install packages:
```bash
npm install
```
Then run the development server (defaults to port 8777):
```bash
npm run dev
```
Alternatively, run the frontend on any port you want:
```bash
npm run dev -- -p 8700
```


### Backend
Install python dependencies, cd into the `backend` directory, and run the following (defaults to port 8000):
```bash
python main.py
```


With both the frontend and backend running, open [http://localhost:8777](http://localhost:8777) with your browser to see the result.


## Development

### Backend tests

Tests and coverage settings live in `pyproject.toml` (`testpaths`, `pythonpath`, and `[tool.coverage.run]`). Run **pytest from the repository root** (`js-ml-dashboard`) so those paths resolve correctly.

You need [pytest](https://pytest.org/) and the [pytest-cov](https://pytest-cov.readthedocs.io/) plugin in your environment (for example `conda install pytest-cov` or install the project’s optional dev extras).

Run the suite:

```bash
pytest
```

Run tests with a line-by-line coverage report for application code under `backend/` (test modules under `backend/tests/` are omitted from the report via config):

```bash
pytest --cov=./backend --cov-report=term-missing
```

### Frontend tests

Frontend tests use [Vitest](https://vitest.dev/) and [Testing Library](https://testing-library.com/). 
From the `frontend/` directory, run:

```bash
npm test
```

Coverage (writes `frontend/coverage/cobertura-coverage.xml` for Codecov):

```bash
npm run test:coverage
```

Tests live in `frontend/tests/`. This is a small suite focused on dataset-generator helpers (schema loading, generate payload/validation, chat form updates, markdown sanitization) plus one page-level flow. It does not cover Plotly visualization pages.

## Adding Datasets & Models

NOTE: Dataset filenames **must** be in the format `{dataset-name}_dataset.pkl`, where `{dataset-name}` CANNOT contain underscores!

Models are served through an MLflow Model Registry (`backend/model_registry.py`) backed by a local SQLite database (`backend/mlflow.db`) and artifact directory (`backend/mlartifacts/`), both gitignored. Seed the registry from `backend/models/*.pkl` with:

```bash
python backend/model_registry.py
```

If `MLFLOW_TRACKING_URI` is unset and the local registry is empty, the backend seeds it automatically on first request. To inspect registered models and metrics locally:

```bash
mlflow ui --backend-store-uri sqlite:///backend/mlflow.db
```

Set `MLFLOW_TRACKING_URI` (and optionally `MLFLOW_ARTIFACT_ROOT`) to point at an external MLflow store.

## Environment variables

The Dataset Generator AI chat defaults to Groq, which requires a Groq API key. Create a `.env` file in the repo root:

```bash
GROQ_API_KEY=your_key_here
```

To use a different provider or model, keep the Groq key and add the two knobs below. There is no automatic fallback.

```bash
# groq (default) or openai
CHAT_PROVIDER=groq
# optional; defaults per provider:
#   groq: openai/gpt-oss-120b
#   openai: gpt-4.1-mini
CHAT_MODEL=openai/gpt-oss-120b
OPENAI_API_KEY=your_key_here
```

Switch by editing `CHAT_PROVIDER` / `CHAT_MODEL` and restarting the backend. Get a Groq key from the [Groq console](https://console.groq.com/). For local Docker, `docker-compose.yml` loads this file via `env_file`. In production, set the selected provider's API key as a runtime environment variable or secret.

Optionally, to enable langsmith tracing:
```bash
LANGSMITH_TRACING="true"
LANGSMITH_API_KEY=your_key_here
```

### Admin login (optional)

The site is guest-mode by default. There is no Sign in link in the UI, and
`/admin` never offers a “create account” form. Provision the account yourself,
then sign in at [http://localhost:8777/admin](http://localhost:8777/admin).

From `backend/`:

```bash
python -m auth.create_admin --username <choose_your_username>
```

That writes `backend/admin.json` (gitignored) and prints the same JSON to
stdout. Delete the file and rerun the command to choose a new username and
password. For `docker compose`, put that JSON in `ADMIN_ACCOUNT_JSON` (same as
production) or bind-mount `./backend/admin.json` after the file exists.

On AWS App Runner the container disk is empty after each deploy. Paste that
printed JSON into Secrets Manager, then set the App Runner environment variable
`ADMIN_ACCOUNT_JSON` to the secret (same three keys: `username`,
`password_hash`, `session_secret`). Do not put the raw password in the secret.

To lock already-wired features without code changes:

```bash
AUTH_ADMIN_ONLY_FEATURES=schemas.write
```


## Deploying the app to AWS

The app is deployed as a single Docker image to [Amazon ECR](https://aws.amazon.com/ecr/) and run on [AWS App Runner](https://aws.amazon.com/apprunner/). Replace `<AWS-account-ID>` with your AWS account ID and adjust the region if needed.

### 1. Build and test locally

```bash
docker compose up --build
```

Verify the app works at [http://localhost:8777](http://localhost:8777) before pushing.

### 2. Log in to ECR

```bash
aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin <AWS-account-ID>.dkr.ecr.us-east-1.amazonaws.com
```

### 3. Tag the image

```bash
docker tag js-ml-dashboard-app:latest <AWS-account-ID>.dkr.ecr.us-east-1.amazonaws.com/js-ml-dashboard:latest
```

### 4. (NOTE: only needed the 1st time, then SKIP this step in future runs) Create the ECR repository

```bash
aws ecr create-repository --repository-name js-ml-dashboard
```

### 5. Push to ECR

```bash
docker push <AWS-account-ID>.dkr.ecr.us-east-1.amazonaws.com/js-ml-dashboard:latest
```

### 6. Deploy on App Runner

In the AWS console, go to **App Runner** → **Services** → js-ml-dashboard → **Deploy**. If the service is configured to use the `latest` tag, it will pull the new image automatically.

You will need to set environment variables `GROQ_API_KEY` in order for the AI Assistant in the dataset-generator page to function (as well as `LANGSMITH_API_KEY` `LANGSMITH_TRACING="true"` optionally, to enable LLM chat tracing). In AWS, go to App Runner > Services > js-ml-dashboard, then click the "Configuration" tab. Go to the "Configure service" section and click "Edit", then add your API key & value and click Save.
