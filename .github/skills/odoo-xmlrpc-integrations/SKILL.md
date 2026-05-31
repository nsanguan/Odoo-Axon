---
name: odoo-xmlrpc-integrations
description: 'Use for Odoo 19 XML-RPC integrations: Python clients, authentication, API keys, execute_kw calls, search_read, create/write/unlink flows, relational command payloads, model introspection, fault handling, and migration-aware guidance toward JSON-2.'
argument-hint: '[integration task, model, or endpoint]'
user-invocable: true
---

# Odoo XML-RPC Integrations (v19)

Use this skill when building or fixing external integrations against Odoo 19 through `/xmlrpc/2/common` and `/xmlrpc/2/object`.

## When to Use

- Build a Python integration that reads or writes Odoo records over XML-RPC.
- Troubleshoot authentication, API key usage, permissions, or `execute_kw` payloads.
- Implement model introspection with `fields_get` or `ir.model` before integrating.
- Encode domains, pagination, or relational field commands for `create` and `write`.
- Review an XML-RPC integration for performance, access-rights issues, or future migration risk.

## v19 Notes

- XML-RPC is still supported in Odoo 19.
- The preferred credential for automation is an API key used in place of the password.
- The external RPC APIs are scheduled for removal in Odoo 22, so new integrations should isolate transport code to simplify a later move to JSON-2.
- External API availability depends on the deployed Odoo plan and hosting mode.

## Procedure

1. Confirm the instance URL, database name, login, and API key or password.
2. Call `common.version()` first to validate connectivity.
3. Authenticate through `/xmlrpc/2/common` and store the returned `uid`.
4. Use `/xmlrpc/2/object` with `execute_kw` for model methods.
5. Start with `search_read` or `fields_get` before implementing broader write flows.
6. Keep the integration layer small and reusable so transport migration to JSON-2 stays localized.

## Working Rules

1. Prefer API keys over user passwords for long-lived integrations.
2. Always request explicit field lists on `read` or `search_read`; do not fetch all readable fields unless that is truly required.
3. Paginate searches with `offset` and `limit` for large datasets.
4. Treat access errors, validation errors, and missing-field faults as normal integration cases that need structured handling.
5. For Many2many and One2many writes, send ORM command tuples, not raw nested objects.
6. Keep date, datetime, and binary payload formats aligned with Odoo field expectations.

## Common Patterns

- Connectivity and auth: `version`, `authenticate`
- Data reads: `search`, `search_count`, `read`, `search_read`
- Data writes: `create`, `write`, `unlink`
- Discovery: `fields_get`, `ir.model`, `ir.model.fields`
- Safety: retry only on transport failures, not on business-rule failures

## References

- [Integration patterns](./references/integration-patterns.md)
- [Validation and repo anchors](./references/validation-and-anchors.md)
- [Python example client](./assets/python_xmlrpc_client.py)