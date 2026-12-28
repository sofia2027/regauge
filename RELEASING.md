# Releasing

GitHub sends each release to PyPI. There is no token to store or paste.

1. Set the new version in `pyproject.toml` and `src/regauge/__init__.py`, and describe the
   changes in `CHANGELOG.md`.
2. Run `python tools/years_of_flow.py`. It asks four agencies which gauges measure the flow, and
   takes about twelve minutes.
3. Run `pytest -m network`, which loads real flows. GitHub runs the other tests.
4. If the way flows are estimated has changed, add the gauges in `benchmarks/results` and
   `benchmarks/looked_at.txt` to `benchmarks/known_gauges.txt`: they are not unseen any more. Only do
   it then, because that list is part of the random draw. Run `benchmarks/unseen_gauges.py` with
   another `SEED`, and update the numbers in `benchmarks/README.md`, `README.md` and the notebook.
5. Push to `main` and wait for the checks to pass. If the notebook needs the new version, it
   does not run until the release is out, so do the next step right after.
6. On GitHub, open **Releases > Draft a new release**, create the tag `v` plus the version
   (for example `v0.1.0`), and publish it.

PyPI accepts a version number only once, even if that release is deleted later.
