# SEO Auditor — Source Folder / Project Sources Guide
Version: 1.0  
Prepared: 2026-12-25

## Keep as active project sources

| Item | Action | Reason |
|---|---|---|
| `seo-audit-current.zip` | KEEP temporarily as the current source-code baseline | This is the code snapshot to repair. Keep an untouched backup until fixes are tested. |
| `SEO_AUDITOR_REPAIR_SPEC.md` | KEEP; make this the active repair specification | It defines the defects, required behavior, implementation order, and acceptance tests. |
| `13_FILE_BY_FILE_EXECUTION_PLAN.md` | KEEP | Useful file inventory and dependency/implementation map. The repair spec supplements it. |
| `SEO_AUDITOR_MASTER_PLAN.zip` | KEEP as reference, not as the day-to-day repair checklist | It contains the original product, architecture, feature, and roadmap specifications. |
| `audit.py` | KEEP only if it is the current standalone entry-point reference; otherwise rely on the copy inside the source ZIP | Avoid two competing editable copies. Compare hashes/content before deciding which is canonical. |

## Keep as test evidence / reference, not active source code

| Item | Action | Reason |
|---|---|---|
| `output.zip` | KEEP in an Evidence / Baseline folder | It is the captured output to reproduce and compare against; it is not source code. |
| `html dashboard.txt` | KEEP in Evidence / Baseline | It is the readable dashboard/metrics snapshot used to identify reporting defects. |
| `seo-audit-current.zip` original copy | KEEP immutable as `baseline_original` | Never overwrite the only known baseline while repairing. |

## Remove from active Sources (after saving a baseline copy)

| Item | Action | Reason |
|---|---|---|
| `__pycache__/` folders and `*.pyc` | REMOVE from source package | Generated Python bytecode; not editable source. |
| `logs/seo_auditor.log` | MOVE to evidence, then exclude from active source package | Run-specific log, not application source. |
| Empty directories | OMIT from ZIP | They do not add source content. |
| Generated `output/` reports and workbook companion JSON | KEEP only in baseline evidence, not active source code | Generated artifacts, not source modules. |
| Duplicate standalone `audit.py` when identical to ZIP copy | REMOVE duplicate from active sources | Prevent ambiguity about which copy is authoritative. |

## Do not delete these

- `config/`, `crawler/`, `extraction/`, `analysis/`, `storage/`, `reporting/`, `cli/`, `utils/`
- `reporting/templates/dashboard.html`
- `requirements.txt`, `pyproject.toml`, `.env.example`, `.gitignore`, `README.md`
- Existing test files, if present in a fuller working checkout
- Raw JSON datasets and Excel companion files from the baseline evidence

## Recommended clean Sources layout

```text
SEO_AUDITOR_PROJECT/
├── 00_REPAIR_HANDOFF/
│   ├── SEO_AUDITOR_REPAIR_SPEC.md
│   └── SOURCE_FOLDER_GUIDE.md
├── 01_CURRENT_SOURCE_BASELINE/
│   └── seo-audit-current.zip
├── 02_PROJECT_REFERENCE/
│   ├── SEO_AUDITOR_MASTER_PLAN.zip
│   └── 13_FILE_BY_FILE_EXECUTION_PLAN.md
└── 03_BASELINE_EVIDENCE/
    ├── output.zip
    └── html dashboard.txt
```

If the project Sources UI does not support folders, keep those same files with clear prefixes:
- `REPAIR - SEO Auditor - Specification.md`
- `REPAIR - SEO Auditor - Source Folder Guide.md`
- `BASELINE - SEO Auditor - Source Code.zip`
- `REFERENCE - SEO Auditor - Master Plan.zip`
- `REFERENCE - SEO Auditor - File Execution Plan.md`
- `EVIDENCE - SEO Auditor - Output.zip`
- `EVIDENCE - SEO Auditor - Dashboard Metrics.txt`

## Source-of-truth rules

1. The untouched source ZIP is the baseline, not the working copy.
2. The repair specification is the current authority for what to fix.
3. The master plan remains product/architecture reference.
4. The file-by-file plan remains a useful implementation inventory.
5. Output ZIP and dashboard text are evidence, not code.
6. When a repaired source ZIP is created, version it (for example `seo-auditor-v1.1-repaired.zip`) and retain the original baseline.
7. Do not remove the baseline evidence until all acceptance tests pass and the new output has been compared with it.
