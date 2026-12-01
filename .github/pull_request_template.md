## Summary

<!-- Describe what this PR changes and why. -->

Closes #

## Target Branch Check

- [ ] This PR is branched off **`dev`** and targets **`dev`** (never `main`, except maintainer release PRs from `dev` → `main`).

## Testing

**Blender version(s) tested:**
- [ ] Blender 4.4 / 4.5 LTS
- [ ] Blender 5.x

**Checks run:**
- [ ] `python -m compileall -q __init__.py source dependencies/expy_kit tests`
- [ ] `python -m pytest tests -q`
- [ ] Relevant `tests/run_blender_test.py` tests passed

## Checklist

- [ ] Regression test(s) added/updated in the matching `tests/<domain>/` folder (if applicable).
- [ ] No unguarded Blender 5-only API calls (compatible with Blender 4.4+ and 5.x).
- [ ] No stray files in the repo root or hardcoded local paths.
- [ ] If native Rust code under `native/` was changed, build instructions in `native/README.md` were followed.
