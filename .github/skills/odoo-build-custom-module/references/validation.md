# Validation Checklist

Use the narrowest check that proves the custom module is installable.

## Quick Checks

- Syntax check the addon tree:

```bash
python3 -m compileall addons/<module_name>
```

- Confirm manifest file names and XML paths match the files on disk.
- Confirm every model in access CSV resolves to a generated `model_<technical_name>` record.

## Odoo Checks

- First install:

```bash
python3 odoo-bin -d <db> -i <module_name> --stop-after-init
```

- Update after changing models, views, security, or data files:

```bash
python3 odoo-bin -d <db> -u <module_name> --stop-after-init
```

- Run module tests when behavior is non-trivial:

```bash
python3 odoo-bin -d <db> -u <module_name> --test-enable --stop-after-init
```

## Common Failures To Check

1. Missing import in `__init__.py`.
2. Manifest missing a data file or loading files in the wrong order.
3. XML action referenced before it exists.
4. Access CSV points to the wrong `model_id`.
5. View references a field that does not exist on the model.
6. Menu points to an action with a wrong XML id.