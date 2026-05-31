# Starter Skeleton

Use this as a compact starter for a custom module.

## Files

```text
addons/academy_custom/
├── __init__.py
├── __manifest__.py
├── models/
│   ├── __init__.py
│   └── academy_course.py
├── security/
│   └── ir.model.access.csv
└── views/
    ├── academy_course_views.xml
    └── academy_menus.xml
```

## `__init__.py`

```python
from . import models
```

## `models/__init__.py`

```python
from . import academy_course
```

## `models/academy_course.py`

```python
from odoo import fields, models


class AcademyCourse(models.Model):
    _name = 'academy.course'
    _description = 'Course'

    name = fields.Char(required=True)
    description = fields.Text()
    active = fields.Boolean(default=True)
```

## `__manifest__.py`

```python
{
    'name': 'Academy Custom',
    'version': '1.0',
    'depends': ['base'],
    'data': [
        'security/ir.model.access.csv',
        'views/academy_course_views.xml',
        'views/academy_menus.xml',
    ],
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
```

## `security/ir.model.access.csv`

```csv
id,name,model_id:id,group_id:id,perm_read,perm_write,perm_create,perm_unlink
access_academy_course_user,academy.course.user,model_academy_course,base.group_user,1,1,1,1
```

## Next Steps

1. Install the module.
2. Add relational fields and search views.
3. Add constraints and tests.
4. Add reports, wizards, or OWL assets only after the base CRUD flow works.