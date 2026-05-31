---
name: odoo-build-custom-module
description: 'Use for building a custom Odoo 19 module in this repository: scaffold a module, define models and fields, wire manifests, add views, menus, actions, security, data files, and tests, then validate with install or update commands. Best when starting a new addon or completing a partial custom module.'
argument-hint: '[module name, business object, or feature]'
user-invocable: true
---

# Build Custom Module

Use this skill when creating a new Odoo module or turning a partial addon into a complete installable module.

## When to Use

- Create a new business addon under `addons/`.
- Scaffold a module and fill in its manifest, models, views, menus, and security.
- Add a new custom model with CRUD screens and supporting data files.
- Build the first installable slice of an addon before adding reports, wizards, or OWL assets.

## Working Rules

1. Start with the smallest installable module slice: manifest, Python package, at least one model, one view, one action, one menu, and access rights.
2. Prefer module names, model names, XML ids, and file names that align with nearby addons in this repository.
3. Put every file that must load at install time in `__manifest__.py` and keep ordering correct.
4. Treat security as part of the initial module, not follow-up work.
5. Validate with module install or update as soon as the first slice is complete.

## Procedure

1. Choose the module directory and technical names.
2. Scaffold the module or create the minimal package structure.
3. Add `__manifest__.py` with dependencies and ordered data files.
4. Create the model in `models/` and import it from `models/__init__.py` and module `__init__.py`.
5. Add base views, an action, and menus.
6. Add `security/ir.model.access.csv` and any group definitions needed for the first slice.
7. Add demo or seed data only if the feature needs it.
8. Install or update the module in a database and fix any loading errors before expanding scope.

## Minimum Installable Slice

- `__init__.py`
- `__manifest__.py`
- `models/__init__.py`
- `models/<model_file>.py`
- `views/<module>_views.xml`
- `views/<module>_menus.xml` or equivalent action and menu XML
- `security/ir.model.access.csv`

## References

- [Build workflow](./references/build-workflow.md)
- [Validation checklist](./references/validation.md)
- [Starter skeleton](./assets/module-skeleton.md)