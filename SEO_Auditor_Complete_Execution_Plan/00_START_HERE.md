# SEO Auditor — Complete Execution Plan

**Purpose:** This package is the file-by-file implementation blueprint for upgrading the supplied Python terminal SEO auditor into the agreed local SEO Intelligence Platform.

## Read these documents in order

1. `01_MASTER_EXECUTION_PLAN.md` — product boundaries, architecture and development strategy.
2. `02_EXISTING_CODEBASE_AUDIT.md` — what is actually present in the uploaded ZIP and the confirmed issues.
3. `planning_tables/SEO_Auditor_File_Execution_and_Dependencies.xlsx` → `EXISTING FILE ACTIONS` and `NEW FILES` tabs — every existing project file classified and every planned new file listed.
4. The same workbook → `EXECUTION ORDER` tab — ordered build sequence, starting point, file-level tasks, dependencies and exit criteria.
5. The same workbook → `PYTHON DEPENDENCIES` and `FRONTEND DEPENDENCIES` tabs — current declarations, missing declarations and new packages.
6. `06_TARGET_PROJECT_STRUCTURE.md` — target folder tree.
7. `07_DATA_CONTRACT_AND_REPORTING_PLAN.md` — single source of truth, record states and report parity.
8. `08_TESTING_AND_ACCEPTANCE_PLAN.md` — validation gates and acceptance tests.
9. `09_SCOPE_EXCLUSIONS_AND_RISKS.md` — included scope, explicit exclusions and limitations.
10. `10_MIGRATION_DELETION_AND_ROLLBACK.md` — safe file retirement, cleanup and rollback rules.
11. `11_NEW_FILE_SPECIFICATIONS.md` — purpose of every planned new file.
12. The same workbook → `35 CATEGORY TRACEABILITY` tab — maps all 35 audit categories to source foundations, planned work, dashboard routes and phases.
13. The same workbook → `DELETE & PRESERVE` tab — what may be cleaned and what must be retained.

The `references/` directory contains copies of the planning documents and the uploaded dashboard text snapshot. The source-code ZIP itself is not duplicated inside this plan ZIP; this plan was prepared against `seo-audit-current.zip`.

## Important reading rules

- “Existing foundation” does **not** mean production-ready or fully connected.
- “Modify” does not mean overwrite without a baseline test and review.
- No existing application source file is approved for immediate deletion.
- Generated output samples and audit history must be preserved.
- The exact package versions must be resolved and pinned during implementation after compatibility testing; the dependency register identifies packages, not a claim that they are installed on your PC.
- No code has been changed by producing this plan.
