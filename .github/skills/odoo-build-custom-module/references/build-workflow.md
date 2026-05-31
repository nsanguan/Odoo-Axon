# Build Workflow

This skill is grounded in the Odoo 19 backend tutorial and adapted to this repository.

## Module Structure

An Odoo module is a Python package plus a manifest and installable data files.

Typical structure:

```text
addons/<module_name>/
├── __init__.py
├── __manifest__.py
├── models/
│   ├── __init__.py
│   └── <model_file>.py
├── security/
│   └── ir.model.access.csv
├── views/
│   ├── <module>_views.xml
│   └── <module>_menus.xml
├── data/
├── demo/
├── wizard/
├── report/
└── tests/
```

## Naming Guidance

- Module directory: lowercase with underscores, for example `academy_custom`.
- Model name: dotted technical name, for example `academy.course`.
- Python class: CamelCase, for example `AcademyCourse`.
- XML ids: prefix with the module name.

## First Model Pattern

```python
from odoo import fields, models


class AcademyCourse(models.Model):
    _name = 'academy.course'
    _description = 'Course'
    _order = 'name, id'

    name = fields.Char(required=True, index=True)
    description = fields.Text()
    active = fields.Boolean(default=True)

    # v19: use models.Constraint instead of _sql_constraints
    _name_uniq = models.Constraint('UNIQUE(name)', 'Course name must be unique.')
```

## Manifest Pattern

```python
{
    'name': 'Academy Custom',
    'version': '1.0',
    'summary': 'Custom academy features',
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

## Base View Pattern

```xml
<odoo>
    <record id="view_academy_course_list" model="ir.ui.view">
        <field name="name">academy.course.list</field>
        <field name="model">academy.course</field>
        <field name="arch" type="xml">
            <list>
                <field name="name"/>
                <field name="active"/>
            </list>
        </field>
    </record>

    <record id="view_academy_course_form" model="ir.ui.view">
        <field name="name">academy.course.form</field>
        <field name="model">academy.course</field>
        <field name="arch" type="xml">
            <form>
                <sheet>
                    <group>
                        <field name="name"/>
                        <field name="active"/>
                    </group>
                    <notebook>
                        <page string="Description">
                            <field name="description"/>
                        </page>
                    </notebook>
                </sheet>
            </form>
        </field>
    </record>
</odoo>
```

## Action And Menu Pattern

```xml
<odoo>
    <record id="action_academy_course" model="ir.actions.act_window">
        <field name="name">Courses</field>
        <field name="res_model">academy.course</field>
        <field name="view_mode">list,form</field>
    </record>

    <menuitem id="menu_academy_root" name="Academy" sequence="10"/>
    <menuitem id="menu_academy_course" name="Courses" parent="menu_academy_root" action="action_academy_course" sequence="20"/>
</odoo>
```

## Access Rights Pattern

```csv
id,name,model_id:id,group_id:id,perm_read,perm_write,perm_create,perm_unlink
access_academy_course_user,academy.course.user,model_academy_course,base.group_user,1,1,1,1
```

## Build Order

1. Scaffold or create the package.
2. Add the manifest.
3. Create the first model.
4. Add access CSV.
5. Add list and form views.
6. Add the action and menu.
7. Install the module.
8. Only then add relational fields, computed fields, wizards, reports, or advanced views.

## Expansion Checklist

- Relational fields: use `Many2one`, `One2many`, and `Many2many` only after the base models exist.
- Data files: declare them in manifest order so referenced XML ids already exist.
- Constraints: use `models.Constraint(definition, message)`, `models.Index(definition)`, or `models.UniqueIndex(definition, message)` as class attributes. Do not use `_sql_constraints` (deprecated in v19).
- Wizards: use `models.TransientModel` for dialog flows.
- Reports: add `ir.actions.report` and QWeb templates after core CRUD screens work.
- Tests: add regression tests for business rules and installation-sensitive changes.

## Official Source

Primary reference: Odoo 19 developer tutorial, `Building a Module` and follow-on sections for views, relations, inheritance, constraints, security, wizards, and reporting.