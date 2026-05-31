# Integration Patterns

## Endpoints

- Common endpoint: `<base_url>/xmlrpc/2/common`
- Object endpoint: `<base_url>/xmlrpc/2/object`

## Authentication Flow

```python
import os
import xmlrpc.client

url = os.environ['ODOO_URL'].rstrip('/')
db = os.environ['ODOO_DB']
username = os.environ['ODOO_USERNAME']
password = os.environ['ODOO_API_KEY']

common = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/common", allow_none=True)
version = common.version()
uid = common.authenticate(db, username, password, {})
if not uid:
    raise RuntimeError('Authentication failed')

models = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/object", allow_none=True)
```

## Read Patterns

### `search_read`

Use this for most list retrievals.

```python
partners = models.execute_kw(
    db,
    uid,
    password,
    'res.partner',
    'search_read',
    [[('is_company', '=', True)]],
    {
        'fields': ['name', 'email', 'country_id'],
        'limit': 50,
        'offset': 0,
        'order': 'name asc',
    },
)
```

### `fields_get`

Use this when the model or field contract is uncertain.

```python
field_meta = models.execute_kw(
    db,
    uid,
    password,
    'res.partner',
    'fields_get',
    [],
    {'attributes': ['string', 'type', 'required', 'readonly']},
)
```

## Write Patterns

### Create

```python
partner_id = models.execute_kw(
    db,
    uid,
    password,
    'res.partner',
    'create',
    [{
        'name': 'XML-RPC Customer',
        'email': 'xmlrpc@example.com',
    }],
)
```

### Update

```python
models.execute_kw(
    db,
    uid,
    password,
    'res.partner',
    'write',
    [[partner_id], {
        'phone': '+1 555 0100',
    }],
)
```

### Delete

```python
models.execute_kw(
    db,
    uid,
    password,
    'res.partner',
    'unlink',
    [[partner_id]],
)
```

## Relational Commands

Many2many and One2many write payloads use command tuples.

```python
sale_order_id = models.execute_kw(
    db,
    uid,
    password,
    'sale.order',
    'create',
    [{
        'partner_id': 42,
        'tag_ids': [(6, 0, [3, 5, 8])],
        'order_line': [
            (0, 0, {
                'product_id': 10,
                'product_uom_qty': 2.0,
            }),
        ],
    }],
)
```

Useful commands:

- `(0, 0, values)`: create related record
- `(1, id, values)`: update related record
- `(2, id, 0)`: delete related record
- `(3, id, 0)`: unlink relation only
- `(4, id, 0)`: link existing record
- `(5, 0, 0)`: clear all relations
- `(6, 0, [ids])`: replace with exact ids

## Data Type Notes

- `Date`: send `'YYYY-MM-DD'`
- `Datetime`: send `'YYYY-MM-DD HH:MM:SS'` in the expected server context
- `Binary`: send base64 text
- `Many2one`: send the related record id

## Fault Handling

Handle XML-RPC faults separately from business failures.

```python
from xmlrpc.client import Fault, ProtocolError

try:
    models.execute_kw(db, uid, password, 'res.partner', 'read', [[1]], {'fields': ['name']})
except Fault as exc:
    raise RuntimeError(f'Odoo business or ORM fault: {exc.faultString}') from exc
except ProtocolError as exc:
    raise RuntimeError(f'HTTP transport failure: {exc.errcode} {exc.errmsg}') from exc
```

## Design Guidance

1. Centralize transport creation, authentication, and `execute_kw` wrappers.
2. Keep model-specific operations in small functions per business domain.
3. Log model, method, domain, and field lists, but never log passwords or API keys.
4. Prefer pull patterns that can resume from a high-water mark rather than full reloads.
5. For new greenfield integrations, keep JSON-2 migration in scope because XML-RPC is deprecated on the Odoo roadmap.