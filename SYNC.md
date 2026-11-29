# Keeping statpad-python in sync with the spec

This is a draft for the sporty repository, not part of this package. sporty's `.github/workflows/sdk-sync.yml` keeps statpad-node in sync: on every push to `main` that changes `api/openapi.yaml`, it copies the spec into statpad-node, regenerates the client and opens or updates a `sync/openapi` pull request there. The workflow below does the same for statpad-python. Nothing in sporty has been changed.

## What to add to sporty

Add it as a second file, `.github/workflows/sdk-sync-python.yml`, so a failure in one SDK's sync doesn't hide the other's and each keeps its own concurrency group. It mirrors `sdk-sync.yml` job for job:

- `generate` checks out sporty and statpad-python without credentials, copies the spec, installs the locked dev dependencies with uv and runs `scripts/generate.py`. It holds no secrets, because it runs code from the SDK's dependencies.
- `publish` checks out statpad-python again, replaces the generated files with the artifact and opens, updates or closes the pull request with `SDK_SYNC_TOKEN`. It runs nothing from the SDK.

The generated files are `openapi.yaml`, `src/statpad/_generated/` and `src/statpad/types.py`. statpad-python's CI runs `scripts/check.sh` on the pull request, which regenerates again, type-checks the hand-written client against the new types and runs the tests against the recorded samples, so a spec change that breaks the client fails there.

```yaml
name: SDK sync (Python)

on:
  push:
    branches: [main]
    paths:
      - 'api/openapi.yaml'
      - '.github/workflows/sdk-sync-python.yml'
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: sdk-sync-python
  cancel-in-progress: false

jobs:
  generate:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v7
        with:
          path: sporty
          persist-credentials: false
      - uses: actions/checkout@v7
        with:
          repository: statpad-dev/statpad-python
          path: sdk
          persist-credentials: false
      - uses: astral-sh/setup-uv@v10.4.0
        with:
          working-directory: sdk
      - name: Copy the spec into statpad-python and regenerate its client
        working-directory: sdk
        run: |
          cp ../sporty/api/openapi.yaml openapi.yaml
          uv sync --frozen
          uv run --frozen python scripts/generate.py
      - uses: actions/upload-artifact@v4
        with:
          name: sdk-sync-python
          path: |
            sdk/openapi.yaml
            sdk/src/statpad/_generated
            sdk/src/statpad/types.py
          if-no-files-found: error
          retention-days: 1

  publish:
    needs: generate
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v7
        with:
          repository: statpad-dev/statpad-python
          path: sdk
          persist-credentials: false
      - name: Remove the old generated client
        run: rm -rf sdk/src/statpad/_generated sdk/src/statpad/types.py
      - uses: actions/download-artifact@v4
        with:
          name: sdk-sync-python
          path: sdk
      - name: Open, update or close the sync pull request on statpad-python
        working-directory: sdk
        env:
          GH_TOKEN: ${{ secrets.SDK_SYNC_TOKEN }}
          SHA: ${{ github.sha }}
        run: |
          generated="openapi.yaml src/statpad/_generated src/statpad/types.py"
          if [ -z "$(git status --porcelain -- $generated)" ]; then
            echo "statpad-python already has this spec."
            if [ "$(gh pr view sync/openapi --repo statpad-dev/statpad-python --json state --jq .state 2>/dev/null)" = "OPEN" ]; then
              gh pr close sync/openapi --repo statpad-dev/statpad-python --delete-branch \
                --comment "Closing: statpad-python's main already matches the spec on sporty's main (${SHA:0:7})."
            fi
            exit 0
          fi
          git config user.name "github-actions[bot]"
          git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
          git switch -c sync/openapi
          git add -A $generated
          git commit -m "Sync openapi.yaml from sporty ${SHA:0:7}"
          git push --force "https://x-access-token:${GH_TOKEN}@github.com/statpad-dev/statpad-python.git" sync/openapi
          if [ "$(gh pr view sync/openapi --repo statpad-dev/statpad-python --json state --jq .state 2>/dev/null)" != "OPEN" ]; then
            gh pr create --repo statpad-dev/statpad-python --head sync/openapi --base main --title "Sync the OpenAPI spec" \
              --body "The API's OpenAPI spec changed. This updates openapi.yaml and regenerates src/statpad/_generated and src/statpad/types.py. CI fails here if the change breaks the hand-written client in src/statpad or its tests. This branch is rewritten on every sync, so make any follow-up fixes in a separate pull request."
          fi
```

## Before it can run

1. **Token access.** `SDK_SYNC_TOKEN` must be able to push branches and open pull requests on `statpad-dev/statpad-python` (contents and pull requests: read and write). If it is a fine-grained token limited to statpad-node, add statpad-python to its repositories, or store a second token and use it here. A pull request pushed with a personal or app token triggers statpad-python's CI; one pushed with `GITHUB_TOKEN` would not.
2. **statpad-python on GitHub** needs this package pushed to `main`, including `uv.lock`, because `uv sync --frozen` installs the pinned generator from it.
3. **Docs.** sporty's AGENTS.md describes the TypeScript sync in the line about `@statpad/sdk`. Add a sentence for the Python SDK there when the workflow lands.

## Why the generator is reproducible

`datamodel-code-generator`, `ruff` (which formats the output), mypy and Pyright are pinned to exact versions in `pyproject.toml` and locked in `uv.lock`. The generator's options live in `[tool.datamodel-codegen]`, the output carries no timestamp, and `scripts/generate.py --check` fails when regenerating changes any file. Running `uv run python scripts/generate.py` twice on the same spec gives byte-identical files. The generator needs Python 3.11 or later; uv picks the version in `.python-version` (3.12), so the workflow needs no `setup-python` step.
