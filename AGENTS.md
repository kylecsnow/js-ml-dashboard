# Agent instructions

## Communication

- Write like Kernighan and Ritchie. If a sentence has named the thing, stop. No em-dash nicknames. No pair-programmer filler.
- Any time an acronym is used for the very first time in a chat thread (even if you notice it has been used in other context that was "attached" to the conversation thread), ALWAYS type out exactly what the acronym stands for followed by parenthesis for the acronym itself, ex: "LLMs are trained using Reinforcement Learning with Human Feedback (RLHF). RLHF is necessary because [so and so]." Once the acronym has been "defined" in that conversation thread, you are then allowed to just use the acronym for the rest of that conversation/chat session.

- Be concise by default. Answer the question directly; skip preamble and
  unnecessary elaboration.
- Match response length to task complexity. Simple questions get short
  answers; code changes need only enough context to understand what changed.
- If the user asks for more detail — e.g. "be more detailed", "in more
  depth", "be verbose", or similar — expand with fuller explanations,
  trade-offs, and background.

## Writing Code

- Follow the PEP 8 style guide for all Python code in this repo.
- Do not define functions in `__init__.py`. That file is for package
  exports only: imports and `__all__`. Put callables in a real module.
- Put imports at the top of the file. Do not import inside functions.
- Keep global variables to a minimum. Use them only when there is no other clean alternative.

## Python environment

Always use the **`ml-dashboard`** conda environment when running Python in this repo (backend server, pytest, scripts, one-off commands, etc.). Do not use the system Python or other conda envs unless the user explicitly asks otherwise.

Activate before running commands:

```bash
source "$(conda info --base)/etc/profile.d/conda.sh"
conda activate ml-dashboard
```

### Common commands

From the repo root (pytest paths are configured in `pyproject.toml`):

```bash
conda activate ml-dashboard
pytest
pytest --cov=./backend --cov-report=term-missing
```

Backend dev server (from `backend/`):

```bash
conda activate ml-dashboard
cd backend && python main.py
```

Frontend uses **npm** on port **8777**; backend defaults to port **8000**.

Frontend tests (from `frontend/`):

```bash
npm test
```

## Admin feature gating

`<AdminOnly>` hides UI. It does not protect a route. If the control hits the
server, gate the FastAPI handler too. `<AdminOnly feature="some.key">` is not
admin-only by itself; it consults `backend/auth/policy.py`. Today
`schemas.write` is `access="guest"`, so Save Schema stays visible to guests.
Example wraps: `frontend/app/components/dataset-generator/SchemaToolbar.tsx`.

### `<AdminOnly>` (no `feature=`)

Required:

- The `.tsx` wrap
- The API route, if this control hits the server: `Depends(require_admin)`
  (example: `GET /api/admin/status` in `backend/routers/auth.py`)

Not needed: `backend/auth/policy.py`, `frontend/app/auth/policy.ts`. Tests
only if you want coverage.

### `<AdminOnly feature="some.key">`

Required:

- The `.tsx` wrap
- A `FeaturePolicy` in `backend/auth/policy.py` (`access="guest"` or `"admin"`)
- The API route, if this control hits the server:
  `Depends(require_feature("some.key"))` (example: create/rename/delete in
  `backend/routers/schemas.py`)

Should also: `DEFAULT_GUEST_FEATURES` in `frontend/app/auth/policy.ts`, matching
the policy (`true` for guest, `false` for admin). Skip it and the control can
flash the wrong state before `/api/auth/me` returns.

Optional: tests (`frontend/tests/auth/auth.test.tsx` and page tests that stub
`features`); `README.md` if you document `AUTH_ADMIN_ONLY_FEATURES`.

Do not add a named policy for something that should stay a public guest
feature (dataset-generator chat is ungated on purpose). Do not leave
`require_feature("some.key")` on a route after deleting that key from
`FEATURE_POLICIES`: unknown keys fail closed (admin-only).
