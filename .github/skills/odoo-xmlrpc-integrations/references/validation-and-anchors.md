# Validation And Repo Anchors

## Fast Validation

- Syntax check the sample client:

```bash
python3 -m compileall .github/skills/odoo-xmlrpc-integrations
```

- Validate credentials and connectivity with a minimal `version()` call before implementing writes.
- Prefer `fields_get` against the target model before the first `create` or `write` if the external contract is not already fixed.

## Live Integration Checklist

1. `common.version()` returns a valid response.
2. `authenticate()` returns a non-false `uid`.
3. `search_read()` works on the target model with an explicit field list.
4. A non-destructive method succeeds before any create, write, or unlink call.
5. Relational field payloads are sent as command tuples rather than nested dictionaries.

## Repo Anchors

This repository contains internal XML-RPC examples that are useful for understanding endpoint shape and local expectations.

- `odoo/tests/common.py` sets up `xmlrpc/2/common`, `xmlrpc/2/db`, and `xmlrpc/2/object` test clients.
- `odoo/addons/test_http/tests/test_models.py` contains an `execute_kw` call against `res.users.read`.

## Important v19 Reminder

In Odoo 19, XML-RPC remains available, but `/xmlrpc`, `/xmlrpc/2`, and `/jsonrpc` are scheduled for removal in Odoo 22. Keep the client boundary small so transport migration is a contained change.