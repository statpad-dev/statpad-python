# Contributing

Most of this package is generated from the Statpad API's OpenAPI spec. Know which files are generated before you change anything.

## How the code fits together

- `openapi.yaml` is the API's OpenAPI spec. It comes from the private repository that holds the API, which opens a pull request here whenever the spec changes. Don't edit it here, because the next sync overwrites it.
- `src/statpad/_generated/` and `src/statpad/types.py` are generated from `openapi.yaml` by `scripts/generate.py`. Don't edit them by hand. Run `uv run python scripts/generate.py` and commit the result.
  - `_generated/models.py` holds a `TypedDict` or alias for every schema, written by [datamodel-code-generator](https://github.com/koxudaxi/datamodel-code-generator) with the options under `[tool.datamodel-codegen]` in `pyproject.toml`.
  - `_generated/resources.py` holds the sync and async method groups, one class per API tag and one method per operation, written by `scripts/generate.py` itself.
  - `types.py` re-exports the models as the public `statpad.types` module.
- Everything else in `src/statpad/` is written by hand: the `Statpad` and `AsyncStatpad` clients with the retry logic (`_client.py`), the errors (`_errors.py`), `APIResponse` (`_response.py`) and pagination (`_pagination.py`). Most changes belong here, with tests in `tests/`.
- `tests/samples/` holds real API responses recorded from [statpad.dev/samples](https://statpad.dev/samples/manifest.json). `tests/test_models.py` validates them against the generated types in strict mode with unknown keys rejected, so a spec that drifts from what the API sends fails there.

datamodel-code-generator, ruff, mypy and Pyright are pinned to exact versions in `pyproject.toml` and locked in `uv.lock`, because their releases change the generated code or the checks. datamodel-code-generator needs Python 3.11 or later, so it isn't installed on 3.10; generate on a newer Python. The package itself supports 3.10.

## Checks

You need [uv](https://docs.astral.sh/uv/).

```sh
uv sync
scripts/check.sh
```

`scripts/check.sh` regenerates the client and fails if the generated files don't match `openapi.yaml`. It then runs ruff, mypy and Pyright in strict mode, runs the tests, builds the wheel and sdist, and checks that the wheel contains only the `statpad` package with its `py.typed` marker. CI runs the same script on every pull request and runs the tests on every supported Python.

The tests never call the API. They mock it with [respx](https://lundberg.github.io/respx/).

## Spec updates

When the API's spec changes, a pull request named "Sync the OpenAPI spec" appears here. It updates `openapi.yaml` and the generated files together. If its CI fails, the change broke the hand-written code or its tests. Fix that in a separate pull request, because each sync rewrites the sync branch.

## Releases

To cut a release, update `__version__` in `src/statpad/_version.py` and merge the change, then publish a GitHub release tagged `v<version>`. `.github/workflows/release.yml` checks that the tag matches `__version__`, runs `scripts/check.sh`, and uploads the wheel and sdist to PyPI with trusted publishing from the `pypi` environment, so no PyPI token is stored in the repository. The first release needs a trusted publisher on PyPI for the project `statpad` (owner `statpad-dev`, repository `statpad-python`, workflow `release.yml`, environment `pypi`), added as a pending publisher before the project exists; see https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/. Publish the docs page at https://statpad.dev/docs/python-sdk before a release, because the Documentation URL is baked into its metadata.
