# 10. Migration, deletion and rollback policy

## 10.1 No immediate source deletion

**No existing application source file is approved for deletion at the start of this plan.** The crawler, extractors, analyzers, data manager and report generators are valuable working foundations. Deletion decisions are deferred until a replacement has equivalent tests and output parity.

## 10.2 Files to preserve as-is initially

- All package `__init__.py` files unless an export/import requirement is proven.
- `utils/logging.py`, `utils/normalization.py`, `utils/validators.py` — shared utilities; use and test before changing.
- `extraction/forms.py` — preserve but do not expand/wire into the excluded Forms/Conversion audit module.
- `crawler/robots.py` — preserve policy foundation; only change for a specific tested gap.
- `crawler/scheduler.py` — preserve its crawl queue/scheduling role. This is not recurring audit scheduling.
- `reporting/templates/dashboard.html` and `reporting/html_report.py` — preserve as legacy report/fallback until React reaches feature and data parity.
- `output/` sample workbooks, JSON, dashboard and `logs/seo_auditor.log` — preserve as evidence and regression reference. Do not edit generated outputs manually.
- Uploaded `html dashboard.txt` — reference snapshot only, not source code.

## 10.3 Files to modify/extend

See the `EXISTING FILE ACTIONS` sheet in `03_FILE_BY_FILE_ACTION_MATRIX.xlsx`. Most modifications are additive and should be made only after baseline tests. The first critical changes are canonical contracts, persistence, issue classification, and orchestration—not visual redesign.

## 10.4 Safe cleanup

- `__pycache__/` and `*.pyc` are generated Python bytecode and can be removed from a clean source checkout; add ignore rules.
- `frontend/node_modules/`, `frontend/dist/`, `.venv/`, `.pytest_cache/`, coverage artifacts and temporary build files are regenerable and should be ignored, not committed.
- Runtime `logs/` can be rotated by policy but do not delete the supplied log before it has been reviewed/archived.
- Generated `output/` audit reports must not be deleted as part of source cleanup. Future audit output should move to the per-audit archive under `audits/`; keep old outputs readable.

## 10.5 Legacy dashboard retirement condition

Do not delete `reporting/templates/dashboard.html` or `reporting/html_report.py` until all of these are true:

1. React displays every required category and page-level field from canonical data.
2. React issue/diagnostic states reconcile with Excel and Word/PDF exports.
3. Saved audits reopen correctly.
4. The local launcher serves the built React application.
5. Regression tests pass on the supplied sample dataset.
6. A user-approved release confirms the legacy dashboard is no longer needed.

Even after retirement, retaining the old renderer as a fallback may be preferable to deleting it.

## 10.6 Rollback

- Create a version-control commit/backup before each phase.
- Keep the original uploaded ZIP untouched.
- Database schema changes use numbered migrations and backups.
- Do not mutate old audit databases in place without migration backup.
- Keep generated report versions immutable per audit.
- If React/API fails, current CLI and Jinja report remain available during the transition.
