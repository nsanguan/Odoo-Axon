# Repository Conventions

## Version Anchor

This workspace is Odoo 19. The authoritative version file is `odoo/release.py`.

## Source Layout

- `addons/`: first-party application addons used by this repository.
- `odoo/addons/`: framework, test, and additional core addons.
- `odoo/`: server framework, ORM, HTTP layer, module loading, and tooling.
- `setup/`: packaging and installation helpers.

## Addon Shape

Typical addon slices live under one module directory and are wired through `__manifest__.py`.

- `__manifest__.py`: dependencies, data files, demo files, assets, hooks.
- `models/`: ORM logic.
- `views/`: form, tree, search, kanban, settings, templates, menus, actions.
- `security/`: `ir.model.access.csv`, groups, record rules.
- `wizard/`: transient models and wizard views.
- `report/`: report actions and templates.
- `data/`: sequences, cron, defaults, mail templates, config data.
- `static/src/`: JS, OWL, SCSS, and other web assets.
- `tests/`: targeted regression and behavior tests.

## Implementation Heuristics

1. Start from the module that owns the behavior, not the module that only imports or wires it.
2. Search for an existing field, method, action, or XML id before adding a new one.
3. Follow nearby style for decorators, command helpers, exceptions, and naming.
4. Keep recordset operations batch-friendly and avoid per-record searches when a mapped, grouped, or single search can do the job.
5. When adding a model-facing feature, review related security, access groups, and company scoping in the same pass.
6. When changing XML, make sure the referenced field, action, group, and context keys exist.
7. When changing `static/src/`, update the module asset bundle in `__manifest__.py` if the file is newly introduced.

## Good Local Anchors

- Existing addon manifests in `addons/*/__manifest__.py`.
- Neighboring models in `addons/<module>/models/`.
- Similar actions, menus, and views in `addons/<module>/views/`.
- Comparable tests in `addons/<module>/tests/` or `odoo/addons/*/tests/`.

## Odoo 19 ORM Source Layout

The ORM is split across `odoo/orm/` (no monolithic `odoo/models.py` or `odoo/fields.py`):

| Module                          | Contents                                                   |
| ------------------------------- | ---------------------------------------------------------- |
| `odoo/orm/models.py`            | `BaseModel`, `Model`, ORM query methods                    |
| `odoo/orm/model_classes.py`     | Model class building, `_sql_constraints` deprecation guard |
| `odoo/orm/table_objects.py`     | `Constraint`, `Index`, `UniqueIndex`                       |
| `odoo/orm/decorators.py`        | All `@api.*` decorators                                    |
| `odoo/orm/domains.py`           | `Domain` class (AST-based composable domains)              |
| `odoo/orm/commands.py`          | `Command` enum (replaces raw ORM command tuples)           |
| `odoo/orm/fields*.py`           | All field types split into per-family files                |
| `odoo/orm/fields_properties.py` | `Properties`, `PropertiesDefinition`                       |
| `odoo/orm/environments.py`      | `Environment`, `Transaction`                               |

Public imports still work via `from odoo import models, fields, api` and `from odoo.fields import Domain, Command`.

## Key v19 Patterns

### Constraints (replaces `_sql_constraints`)

```python
from odoo import models, fields

class MyModel(models.Model):
    _name = 'my.model'

    name = fields.Char(required=True)

    # Attribute name becomes part of the DB constraint name
    _name_uniq = models.Constraint('UNIQUE(name)', 'Name must be unique.')
    _check_qty = models.Constraint('CHECK(qty > 0)', 'Quantity must be positive.')

    # Unique index (with user-facing message)
    _code_uniq = models.UniqueIndex('(code)', 'Code must be unique.')

    # Regular index
    _state_idx = models.Index('(state)')
```

`_sql_constraints` still runs but emits a `DeprecationWarning` at module load.

### Domain Class

```python
from odoo.fields import Domain

d = Domain('state', '=', 'draft') & Domain('active', '=', True)
records = self.env['my.model'].search(d)
```

### Command Class (relational writes)

```python
from odoo.fields import Command

record.write({'line_ids': [Command.create({'product_id': pid, 'qty': 1})]})
record.write({'tag_ids': [Command.set([1, 2, 3])]})
```

### New Decorators

| Decorator             | Purpose                                             |
| --------------------- | --------------------------------------------------- |
| `@api.readonly`       | Method safe for read-replica routing via RPC        |
| `@api.private`        | Method not callable via XML-RPC/JSON-RPC            |
| `@api.deprecated(msg)`| Emit `DeprecationWarning` when method is called     |
| `@api.model_create_multi` | Batch-safe `create` override                   |

### New Field Types

| Field                   | Use case                                          |
| ----------------------- | ------------------------------------------------- |
| `fields.Json()`         | Unstructured JSON blob (stored as `jsonb`)        |
| `fields.Properties()`   | Dynamic per-container sub-fields (no schema change)|
| `fields.PropertiesDefinition()` | Schema container for `Properties` fields  |

## External Skill Themes Reflected Here

The upstream Odoo skill collection emphasizes quick patterns, model patterns, version awareness, validation, and checking existing implementations before inventing new ones. This workspace skill applies the same approach, but grounds it in this Odoo 19 source tree.