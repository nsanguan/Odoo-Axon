---
name: odoo
description: 'Use for Odoo development in this repository: addons, ORM models, manifests, XML views, security, actions, wizards, reports, OWL/web assets, tests, debugging, and refactors. Detect the module and Odoo version first, inspect nearby existing implementations before adding code, and validate with the narrowest Odoo-specific check.'
argument-hint: '[task, module, or path]'
user-invocable: true
---

# Odoo Development

Use this skill when the task touches Odoo server code, addon structure, XML data, security, web assets, or tests.

## When to Use

- Add or change code under `addons/` or `odoo/addons/`.
- Implement or fix ORM models, fields, computes, constraints, CRUD overrides, wizards, controllers, reports, or server actions.
- Update manifests, security rules, menus, actions, or XML views.
- Modify JS or OWL assets bundled through an addon manifest.
- Review an Odoo change for regressions in access rights, multi-company behavior, data loading order, or upgrade safety.

## Working Rules

1. Anchor on the narrowest owning module, model, view, or test before editing.
2. Check `odoo/release.py` and nearby code to keep the solution aligned with this repository's Odoo version and conventions.
3. Search existing addons before introducing a new model, field, helper, or pattern.
4. Prefer extending current abstractions over inventing parallel ones.
5. Keep addon changes complete: if a new model or feature needs security, manifest entries, views, or tests, add the missing pieces in the same slice.
6. Validate with the smallest Odoo-specific check that can falsify the change.

## Procedure

1. Identify the exact module and behavior.
2. Inspect the nearest implementation surface first: the model, XML view, controller, component, or test that directly controls the behavior.
3. Compare with neighboring addons or core implementations to reuse established patterns.
4. Apply the relevant checklist:
   - Python and ORM work: use batch-friendly recordset code, preserve access rights, and avoid N+1 queries.
   - Manifest and data work: keep `__manifest__.py` dependencies and data files consistent with the added XML, security, and assets.
   - XML views and actions: prefer minimal inheritance, keep domains and contexts explicit, and verify referenced fields and actions exist.
   - Web and OWL work: update the addon asset bundle and follow the surrounding component, service, or view pattern.
5. Run focused validation before widening scope.

## What to Check Before Finishing

- Does the feature already exist in another addon or mixin?
- Are manifest dependencies, data files, and asset bundles complete?
- Are ACLs, record rules, and multi-company implications covered?
- If fields or methods were added, are views, actions, and tests updated where needed?
- Is there a narrower test, module install/update, or syntax check to run?

## References

- [Repository conventions](./references/repo-conventions.md)
- [Validation checklist](./references/validation.md)