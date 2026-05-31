# Validation Checklist

Pick the narrowest check that can disprove the change.

## Fast Checks

- Python syntax for a touched module:

```bash
python3 -m compileall addons/<module>
```

- Python syntax for framework code:

```bash
python3 -m compileall odoo/addons/<module> odoo
```

- Lint or error scan for touched files when available in the editor.

## Odoo Runtime Checks

- Install a module into a test database:

```bash
python3 odoo-bin -d <db> -i <module> --stop-after-init
```

- Update a module after changing business logic, views, security, or data files:

```bash
python3 odoo-bin -d <db> -u <module> --stop-after-init
```

- Run tests for the affected module when the change is behavior-sensitive:

```bash
python3 odoo-bin -d <db> -u <module> --test-enable --stop-after-init
```

## What Validation Should Cover

1. The module still loads after manifest, XML, security, or asset changes.
2. The edited model or action still executes with expected access rights.
3. New fields are visible only where intended and referenced XML ids resolve.
4. Multi-company or company-dependent behavior still works if the feature touches accounting, stock, HR, or configuration.
5. Regression tests are added or updated when the change fixes a bug or changes behavior.