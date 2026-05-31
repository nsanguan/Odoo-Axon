# WHM Module — Implementation Plan
## Warehouse Management (`whm`) — Odoo 19
### Version 3.0 — LPN + WMS + MRP + Logistics + Capacity Management + Auto Racking

---

## Table of Contents

1. [Technical Design Architecture](#1-technical-design-architecture)
2. [Module Manifest & Dependencies](#2-module-manifest--dependencies)
3. [Complete File Structure](#3-complete-file-structure)
4. [Phase 1 — Core LPN Model](#4-phase-1--core-lpn-model)
5. [Phase 2 — MRP Workorder Integration](#5-phase-2--mrp-workorder-integration)
6. [Phase 3 — Logistics / Truck Operations](#6-phase-3--logistics--truck-operations)
7. [Phase 4 — Warehouse Capacity Management](#7-phase-4--warehouse-capacity-management)
8. [Phase 5 — Auto Racking Algorithm](#8-phase-5--auto-racking-algorithm)
9. [Phase 6 — OWL Barcode Smart Warehouse Frontend](#9-phase-6--owl-barcode-smart-warehouse-frontend)
10. [Security & Access Rights](#10-security--access-rights)
11. [Data Files](#11-data-files)
12. [Implementation Sequence](#12-implementation-sequence)
13. [Verification Plan](#13-verification-plan)
14. [Key Decisions & Guardrails](#14-key-decisions--guardrails)

---

## 1. Technical Design Architecture

### 1.1 Inheritance Strategy — Definitive Answer

**Extend `stock.package` via `_inherit`. Do NOT create `whm.lpn`.**

| Binding point | `stock.package` (_inherit) | `whm.lpn` (new model) |
|---|---|---|
| `stock.quant.package_id` → quant inventory | ✅ Automatic | ❌ Quants invisible |
| `stock.move.line.package_id` / `result_package_id` | ✅ All pick/receive/deliver flows | ❌ Move lines won't reference it |
| `stock.putaway.rule` filtering by `package_type_id` | ✅ Automatic | ❌ Must reimplement |
| `barcode.rule` type `'package'` resolves scanned codes | ✅ Automatic | ❌ Needs custom resolver |
| `parent_package_id` / `child_package_ids` (nesting) | ✅ Built-in | ❌ Must rebuild |
| `_put_in_pack()` wizard and picking integration | ✅ Works as-is | ❌ Must reimplement |
| Multi-company `company_id` (computed, recursive, stored) | ✅ Built-in record rules | ⚠️ Must replicate |
| `_check_can_be_used()` override for capacity | ✅ `package=lpn` works directly | ❌ Not recognised as a package |

### 1.2 Capacity Management — Odoo 19 Source Findings

**Existing infrastructure confirmed at source:**

| Existing field/method | Location | Gap WHM fills |
|---|---|---|
| `stock.storage.category.max_weight` | `addons/stock/models/stock_storage_category.py` | No volume field — WHM adds `max_volume` |
| `stock.location.net_weight` / `forecast_weight` | `addons/stock/models/stock_location.py` | No volume utilization — WHM adds `current_volume`, `used_volume_pct` |
| `_check_can_be_used()` | `stock_location.py` L418 | No LPN count gate — WHM overrides via `super()` |
| `_get_putaway_strategy()` | `stock_location.py` L297 | No LPN-aware scoring — WHM auto-rack overlays it |
| `barcode.bus` / `useBus()` | `addons/barcodes/static/src/barcode_handler_field.js` | No LPN prefix interception — WHM adds it |

**No `stock_barcode` addon exists in this repo.** Integration is directly at the `barcodes` service level using the confirmed `useBus(barcode.bus, "barcode_scanned", handler)` pattern.

### 1.3 Domain Model Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         WHM Module Domain Model                             │
├─────────────────────────┬───────────────────────────────────────────────────┤
│  CORE LPN (WMS)         │  stock.package (_inherit)                        │
│                         │  + is_lpn, lpn_state, volume, tare_weight        │
│                         │  + fleet_vehicle_id (truck link)                  │
│                         │  + pack/unpack/merge/split/move actions           │
├─────────────────────────┼───────────────────────────────────────────────────┤
│  CAPACITY MANAGEMENT    │  stock.storage.category (_inherit)               │
│                         │  + max_volume (CBM Float)                         │
│                         │  + max_lpn_count (Integer)                        │
│                         │  stock.location (_inherit)                        │
│                         │  + current_volume, forecast_volume                │
│                         │  + current_lpn_count                              │
│                         │  + used_weight_pct, used_volume_pct, used_lpn_pct │
│                         │  + capacity_status ('ok'/'warning'/'critical')    │
│                         │  + _check_can_be_used() override (+ CBM + LPN)   │
│                         │  whm.location.capacity.snapshot (new Model)      │
├─────────────────────────┼───────────────────────────────────────────────────┤
│  AUTO RACKING           │  whm.auto.rack.config (new Model)                │
│                         │  + whm_get_rack_suggestion() on stock.location   │
│                         │  + 5-stage scored algorithm                       │
├─────────────────────────┼───────────────────────────────────────────────────┤
│  MRP INTEGRATION        │  mrp.workorder (_inherit)                        │
│                         │  + lpn_consume_ids M2many stock.package           │
│                         │  + lpn_fg_id M2one stock.package                  │
│                         │  + action_consume_lpn(), action_pack_fg()         │
├─────────────────────────┼───────────────────────────────────────────────────┤
│  LOGISTICS (TRUCK)      │  stock.picking.batch (_inherit)                  │
│                         │  + lpn_ids M2many stock.package                   │
│                         │  + truck_location_id M2one stock.location         │
│                         │  + departure_date, arrival_date, pod_signed       │
│                         │  + action_load_lpn(), action_unload_lpn()         │
├─────────────────────────┼───────────────────────────────────────────────────┤
│  TRUCK VIRTUAL LOCATION │  stock.location (auto-created per vehicle)       │
│                         │  usage='transit', name='Truck/{plate}'            │
├─────────────────────────┼───────────────────────────────────────────────────┤
│  NEW MODELS             │  whm.unpack.wizard (TransientModel)              │
│                         │  whm.move.wizard (TransientModel)                 │
│                         │  whm.lpn.split.wizard (TransientModel)            │
│                         │  whm.lpn.merge.wizard (TransientModel)            │
│                         │  whm.cycle.count (Model)                          │
│                         │  whm.cycle.count.line (Model)                     │
│                         │  whm.auto.rack.config (Model)                     │
│                         │  whm.location.capacity.snapshot (Model)           │
├─────────────────────────┼───────────────────────────────────────────────────┤
│  FLEET EXTENSION        │  fleet.vehicle (_inherit)                        │
│                         │  + truck_location_id M2one stock.location         │
│                         │  + current_lpn_ids computed O2many                │
├─────────────────────────┼───────────────────────────────────────────────────┤
│  OWL FRONTEND           │  whm_barcode_smart_warehouse.js                  │
│                         │  whm_barcode_smart_warehouse.xml                  │
│                         │  Context: WMS / MRP Workorder / Logistics         │
│                         │  Auto-Rack: ranked suggestion banner               │
└─────────────────────────┴───────────────────────────────────────────────────┘
```

---

## 2. Module Manifest & Dependencies

```python
# addons/whm/__manifest__.py
{
    'name': 'Warehouse Management (WHM)',
    'version': '19.0.3.0.0',
    'summary': 'Advanced LPN Management, Capacity Control, Auto Racking, MRP & Logistics Integration',
    'author': 'Your Company',
    'category': 'Inventory/Warehouse',
    'depends': [
        'stock',               # stock.location, stock.package, stock.storage.category
        'stock_picking_batch', # stock.picking.batch
        'stock_fleet',         # stock.picking.batch.vehicle_id, dock_id
        'mrp',                 # mrp.workorder, mrp.production
        'fleet',               # fleet.vehicle
        'barcodes',            # barcode_service.js, useBus hook
    ],
    'data': [
        'security/whm_security.xml',
        'security/ir.model.access.csv',
        'data/whm_sequences.xml',
        'data/whm_cron.xml',
        'views/whm_storage_category_views.xml',
        'views/whm_location_capacity_views.xml',
        'views/whm_lpn_views.xml',
        'views/whm_workorder_views.xml',
        'views/whm_batch_views.xml',
        'views/whm_menus.xml',
        'wizard/whm_unpack_wizard_views.xml',
        'wizard/whm_move_wizard_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'whm/static/src/js/whm_barcode_smart_warehouse.js',
            'whm/static/src/xml/whm_barcode_smart_warehouse.xml',
        ],
    },
    'license': 'LGPL-3',
}
```

---

## 3. Complete File Structure

```
addons/whm/
├── __init__.py
├── __manifest__.py
├── models/
│   ├── __init__.py
│   ├── whm_lpn.py                    # stock.package _inherit — LPN core
│   ├── whm_storage_category.py       # stock.storage.category _inherit — max_volume, max_lpn_count
│   ├── whm_location_capacity.py      # stock.location _inherit — utilization + auto-rack algorithm
│   ├── whm_auto_rack.py              # whm.auto.rack.config model
│   ├── whm_capacity_snapshot.py      # whm.location.capacity.snapshot model + cron method
│   ├── whm_workorder.py              # mrp.workorder _inherit
│   ├── whm_batch_logistics.py        # stock.picking.batch _inherit
│   └── whm_fleet_vehicle.py          # fleet.vehicle _inherit
├── wizard/
│   ├── __init__.py
│   ├── whm_unpack_wizard.py
│   ├── whm_move_wizard.py
│   ├── whm_split_wizard.py
│   └── whm_merge_wizard.py
├── data/
│   ├── whm_sequences.xml
│   └── whm_cron.xml
├── security/
│   ├── whm_security.xml
│   └── ir.model.access.csv
├── views/
│   ├── whm_storage_category_views.xml
│   ├── whm_location_capacity_views.xml
│   ├── whm_lpn_views.xml
│   ├── whm_workorder_views.xml
│   ├── whm_batch_views.xml
│   └── whm_menus.xml
└── static/
    └── src/
        ├── js/
        │   └── whm_barcode_smart_warehouse.js
        └── xml/
            └── whm_barcode_smart_warehouse.xml
```

---

## 4. Phase 1 — Core LPN Model

**File:** `models/whm_lpn.py`

```python
# Part of WHM. See LICENSE file for full copyright and licensing details.
"""LPN (License Plate Number) management — extends stock.package.

All native inventory operations (quant tracking, reservation, putaway,
barcode scanning, move lines, picking flows) remain intact because
stock.quant.package_id already points to stock.package.
"""
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class WhmLpn(models.Model):
    _inherit = 'stock.package'
    _description = 'LPN — Warehouse Management'

    # ── LPN Identity ─────────────────────────────────────────────────────────

    is_lpn = fields.Boolean(
        'Is LPN',
        default=False,
        index=True,
        help='Marks WHM-managed LPNs. Plain stock packages have this False.',
    )
    origin_ref = fields.Char(
        'Vendor LPN Ref',
        index='btree_not_null',
        help='External/vendor-provided LPN code for cross-reference.',
    )

    # ── Lifecycle State ───────────────────────────────────────────────────────

    lpn_state = fields.Selection(
        selection=[
            ('draft', 'Draft'),
            ('active', 'Active'),
            ('in_transit', 'In Transit'),
            ('on_truck', 'On Truck'),
            ('shipped', 'Shipped'),
            ('empty', 'Empty'),
        ],
        string='LPN Status',
        default=False,
        index=True,
        tracking=True,
        copy=False,
    )

    # ── Physical Dimensions ───────────────────────────────────────────────────

    tare_weight = fields.Float('Tare Weight (kg)', digits='Stock Weight')
    gross_weight = fields.Float(
        'Gross Weight (kg)',
        compute='_compute_gross_weight',
        store=True,
        digits='Stock Weight',
    )
    volume = fields.Float('Volume (m³)', digits=(10, 4))

    # ── Fleet / Truck Link ────────────────────────────────────────────────────

    fleet_vehicle_id = fields.Many2one(
        'fleet.vehicle',
        string='Assigned Truck',
        index='btree_not_null',
        ondelete='set null',
        copy=False,
    )
    batch_id = fields.Many2one(
        'stock.picking.batch',
        string='Logistics Trip',
        index='btree_not_null',
        copy=False,
    )

    # ── Timestamps ────────────────────────────────────────────────────────────

    last_move_date = fields.Datetime('Last Move Date', readonly=True, copy=False)

    # ────────────────────────────────────────────────────────────────────────
    # Constraints
    # ────────────────────────────────────────────────────────────────────────

    _lpn_origin_ref_uniq = models.UniqueIndex(
        '(origin_ref) WHERE origin_ref IS NOT NULL',
        'Vendor LPN reference must be unique.',
    )

    # ────────────────────────────────────────────────────────────────────────
    # Computed
    # ────────────────────────────────────────────────────────────────────────

    @api.depends('shipping_weight', 'tare_weight')
    def _compute_gross_weight(self):
        for lpn in self:
            lpn.gross_weight = lpn.shipping_weight + lpn.tare_weight

    # ────────────────────────────────────────────────────────────────────────
    # ORM overrides
    # ────────────────────────────────────────────────────────────────────────

    @api.model_create_multi
    def create(self, vals_list: list[dict]) -> 'WhmLpn':
        for vals in vals_list:
            if vals.get('is_lpn') and not vals.get('name'):
                vals['name'] = self.env['ir.sequence'].next_by_code('whm.lpn.auto') or '/'
                vals.setdefault('lpn_state', 'draft')
        return super().create(vals_list)

    # ────────────────────────────────────────────────────────────────────────
    # State transitions
    # ────────────────────────────────────────────────────────────────────────

    def action_activate(self):
        self.filtered(lambda l: l.lpn_state == 'draft').write({'lpn_state': 'active'})

    def action_set_on_truck(self, vehicle_id: int, batch_id: int):
        self.write({
            'lpn_state': 'on_truck',
            'fleet_vehicle_id': vehicle_id,
            'batch_id': batch_id,
            'last_move_date': fields.Datetime.now(),
        })

    def action_set_in_transit(self):
        self.filtered(
            lambda l: l.lpn_state in ('active', 'on_truck')
        ).write({'lpn_state': 'in_transit', 'last_move_date': fields.Datetime.now()})

    def action_ship(self):
        self.filtered(
            lambda l: l.lpn_state in ('on_truck', 'in_transit')
        ).write({
            'lpn_state': 'shipped',
            'fleet_vehicle_id': False,
            'batch_id': False,
            'last_move_date': fields.Datetime.now(),
        })

    # ────────────────────────────────────────────────────────────────────────
    # Pack / Unpack / Move / Merge / Split
    # ────────────────────────────────────────────────────────────────────────

    def action_open_pack_wizard(self):
        self.ensure_one()
        if self.lpn_state == 'shipped':
            raise UserError(f'LPN {self.name} has been shipped and cannot accept new contents.')
        return {
            'type': 'ir.actions.act_window',
            'name': f'Pack into {self.name}',
            'res_model': 'stock.put.in.pack',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_result_package_id': self.id},
        }

    def action_full_unpack(self):
        for lpn in self:
            lpn._check_unpack_allowed()
            if not lpn.contained_quant_ids:
                raise UserError(f'LPN {lpn.name} is already empty.')
            contents_summary = lpn._get_contents_summary()
            lpn.contained_quant_ids.write({'package_id': False})
            lpn.child_package_ids.write({'parent_package_id': False})
            lpn.write({
                'lpn_state': 'empty',
                'fleet_vehicle_id': False,
                'batch_id': False,
                'last_move_date': fields.Datetime.now(),
            })
            lpn.message_post(
                body=f'<b>Full Unpack</b><br/>Contents released to <em>{lpn.location_id.complete_name}</em>:<br/>{contents_summary}',
                message_type='notification',
            )

    def action_partial_unpack(self):
        self.ensure_one()
        self._check_unpack_allowed()
        return {
            'type': 'ir.actions.act_window',
            'name': f'Partial Unpack — {self.name}',
            'res_model': 'whm.unpack.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_lpn_id': self.id},
        }

    def action_move_lpn(self):
        self.ensure_one()
        if self.lpn_state not in ('active', 'in_transit'):
            raise UserError('Only active or in-transit LPNs can be moved.')
        return {
            'type': 'ir.actions.act_window',
            'name': f'Move LPN {self.name}',
            'res_model': 'whm.move.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_lpn_id': self.id},
        }

    def action_move_lpn_to_location(self, location_id: int):
        """Direct location assignment — called from Auto-Rack confirmation."""
        self.ensure_one()
        dest = self.env['stock.location'].browse(location_id)
        if not dest.exists():
            raise UserError('Target location not found.')
        self.contained_quant_ids.write({'location_id': location_id})
        self.write({'last_move_date': fields.Datetime.now()})
        self.message_post(
            body=f'<b>Auto-Rack Move</b>: LPN moved to {dest.complete_name}.',
            message_type='notification',
        )

    def action_merge_lpns(self):
        if len(self) < 2:
            raise UserError('Select at least two LPNs to merge.')
        if len(self.mapped('location_id')) > 1:
            raise UserError('All LPNs must be in the same location to merge.')
        return {
            'type': 'ir.actions.act_window',
            'name': 'Merge LPNs',
            'res_model': 'whm.lpn.merge.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_source_lpn_ids': [Command.set(self.ids)]},
        }

    def action_split_lpn(self):
        self.ensure_one()
        if not self.contained_quant_ids:
            raise UserError('Cannot split an empty LPN.')
        return {
            'type': 'ir.actions.act_window',
            'name': f'Split LPN {self.name}',
            'res_model': 'whm.lpn.split.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_lpn_id': self.id},
        }

    # ────────────────────────────────────────────────────────────────────────
    # Private helpers
    # ────────────────────────────────────────────────────────────────────────

    def _check_unpack_allowed(self):
        for lpn in self:
            if lpn.lpn_state == 'shipped':
                raise UserError(f'LPN {lpn.name} has been shipped and cannot be unpacked.')
            if lpn.lpn_state == 'on_truck':
                raise UserError(f'LPN {lpn.name} is loaded on a truck. Unload it first.')
            reserved = sum(lpn.contained_quant_ids.mapped('reserved_quantity'))
            if reserved > 0:
                raise UserError(
                    f'LPN {lpn.name} has {reserved} reserved units in open transfers. '
                    f'Cancel or validate those transfers before unpacking.'
                )

    def _get_contents_summary(self) -> str:
        lines = []
        for quant in self.contained_quant_ids:
            lot = f' [{quant.lot_id.name}]' if quant.lot_id else ''
            lines.append(f'{quant.product_id.display_name}{lot}: {quant.quantity} {quant.product_uom_id.name}')
        return '<br/>'.join(lines) or 'No contents'
```

---

## 5. Phase 2 — MRP Workorder Integration

**File:** `models/whm_workorder.py`

```python
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class WhmWorkorder(models.Model):
    _inherit = 'mrp.workorder'

    lpn_consume_ids = fields.Many2many(
        'stock.package',
        'whm_workorder_consume_lpn_rel',
        'workorder_id',
        'lpn_id',
        string='Component LPNs',
        domain=[('is_lpn', '=', True), ('lpn_state', 'in', ('active', 'in_transit'))],
        copy=False,
    )
    lpn_fg_id = fields.Many2one(
        'stock.package',
        string='Finished Goods LPN',
        domain=[('is_lpn', '=', True)],
        copy=False,
    )
    lpn_fg_auto_print = fields.Boolean('Auto-print FG Label', default=True)

    def action_consume_lpn(self, lpn_id: int | None = None):
        self.ensure_one()
        if self.state not in ('ready', 'progress'):
            raise UserError('Workorder must be in Ready or In Progress to consume LPNs.')
        lpns = self.env['stock.package'].browse(lpn_id) if lpn_id else self.lpn_consume_ids
        if not lpns:
            raise UserError('No LPNs selected for consumption.')
        lpns = lpns.filtered(lambda l: l.is_lpn and l.lpn_state in ('active', 'in_transit'))
        if not lpns:
            raise UserError('Selected LPNs are not in an active state for consumption.')

        consumed_lpns = self.env['stock.package']
        for lpn in lpns:
            for move in self.move_raw_ids.filtered(lambda m: m.state not in ('done', 'cancel')):
                for ml in move.move_line_ids.filtered(lambda l: not l.picked):
                    matching_quant = lpn.contained_quant_ids.filtered(
                        lambda q: q.product_id == ml.product_id and q.lot_id == ml.lot_id
                    )
                    if matching_quant:
                        ml.write({'picked': True, 'package_id': lpn.id})
            remaining = sum(lpn.contained_quant_ids.mapped('quantity'))
            if remaining <= 0:
                lpn.write({'lpn_state': 'empty'})
                consumed_lpns |= lpn

        if consumed_lpns:
            self.lpn_consume_ids = [Command.unlink(lpn.id) for lpn in consumed_lpns]
        self.message_post(
            body=f'<b>LPN Consumption</b><br/>Consumed: {", ".join(consumed_lpns.mapped("name")) or "none"}',
            message_type='notification',
        )

    def action_pack_finished_goods(self):
        self.ensure_one()
        if not self.lpn_fg_id:
            lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'active'})
            self.lpn_fg_id = lpn
        else:
            lpn = self.lpn_fg_id
        fg_move_lines = self.production_id.move_finished_ids.move_line_ids.filtered(
            lambda ml: ml.state not in ('done', 'cancel') and not ml.result_package_id
        )
        if fg_move_lines:
            fg_move_lines.write({'result_package_id': lpn.id})
        self.message_post(
            body=f'<b>Finished Goods LPN</b>: {lpn.name} created and packed.',
            message_type='notification',
        )
        if self.lpn_fg_auto_print:
            return self._trigger_lpn_label_print(lpn)
        return True

    def _trigger_lpn_label_print(self, lpn):
        return {'type': 'ir.actions.act_window_close'}

    def button_finish(self):
        result = super().button_finish()
        for wo in self.filtered(lambda w: w.lpn_fg_auto_print and not w.lpn_fg_id):
            wo.action_pack_finished_goods()
        return result
```

---

## 6. Phase 3 — Logistics / Truck Operations

**Files:** `models/whm_batch_logistics.py` + `models/whm_fleet_vehicle.py`

### `whm_batch_logistics.py`

```python
from odoo import api, fields, models
from odoo.exceptions import UserError


class WhmPickingBatch(models.Model):
    _inherit = 'stock.picking.batch'

    lpn_ids = fields.Many2many(
        'stock.package',
        'whm_batch_lpn_rel', 'batch_id', 'lpn_id',
        string='Loaded LPNs',
        domain=[('is_lpn', '=', True)],
        copy=False,
    )
    lpn_count = fields.Integer(compute='_compute_lpn_count', store=True)
    lpn_total_weight = fields.Float(compute='_compute_lpn_totals', store=True, digits='Stock Weight')
    lpn_total_volume = fields.Float(compute='_compute_lpn_totals', store=True, digits=(10, 4))

    truck_location_id = fields.Many2one(
        'stock.location', string='Truck Transit Location',
        domain=[('usage', '=', 'transit')], copy=False,
    )
    departure_date = fields.Datetime(copy=False)
    arrival_date = fields.Datetime(copy=False)
    pod_signed = fields.Boolean('POD Confirmed', default=False, copy=False)
    pod_date = fields.Datetime(readonly=True, copy=False)
    pod_notes = fields.Text(copy=False)

    @api.depends('lpn_ids')
    def _compute_lpn_count(self):
        for batch in self:
            batch.lpn_count = len(batch.lpn_ids)

    @api.depends('lpn_ids.gross_weight', 'lpn_ids.volume')
    def _compute_lpn_totals(self):
        for batch in self:
            batch.lpn_total_weight = sum(batch.lpn_ids.mapped('gross_weight'))
            batch.lpn_total_volume = sum(batch.lpn_ids.mapped('volume'))

    def _get_or_create_truck_location(self):
        self.ensure_one()
        if not self.vehicle_id:
            raise UserError('Assign a vehicle to this trip before loading LPNs.')
        fleet_ext = self.env['fleet.vehicle'].browse(self.vehicle_id.id)
        if fleet_ext.truck_location_id:
            return fleet_ext.truck_location_id
        parent = self.env.ref('stock.stock_location_locations_virtual', raise_if_not_found=False)
        location = self.env['stock.location'].create({
            'name': f'Truck / {self.vehicle_id.license_plate or self.vehicle_id.name}',
            'usage': 'transit',
            'location_id': parent.id if parent else False,
            'company_id': self.company_id.id,
        })
        fleet_ext.truck_location_id = location
        return location

    def action_load_lpn(self, lpn_id: int):
        self.ensure_one()
        lpn = self.env['stock.package'].browse(lpn_id)
        if not lpn.is_lpn:
            raise UserError(f'{lpn.name} is not an LPN.')
        if lpn.lpn_state not in ('active', 'in_transit'):
            raise UserError(f'LPN {lpn.name} is not available for loading.')
        truck_location = self._get_or_create_truck_location()
        self.truck_location_id = truck_location
        lpn.action_set_on_truck(vehicle_id=self.vehicle_id.id, batch_id=self.id)
        self.lpn_ids = [fields.Command.link(lpn.id)]

    def action_depart(self):
        self.ensure_one()
        if not self.lpn_ids:
            raise UserError('No LPNs loaded. Load at least one LPN before departing.')
        self.write({'departure_date': fields.Datetime.now()})
        self.lpn_ids.action_set_in_transit()

    def action_unload_lpn(self, lpn_id: int, notes: str = ''):
        self.ensure_one()
        lpn = self.env['stock.package'].browse(lpn_id)
        if lpn not in self.lpn_ids:
            raise UserError(f'LPN {lpn.name} is not on this truck.')
        lpn.action_ship()
        self.lpn_ids = [fields.Command.unlink(lpn.id)]
        if notes:
            self.pod_notes = (self.pod_notes or '') + f'\n{lpn.name}: {notes}'
        if not self.lpn_ids:
            self.write({
                'pod_signed': True,
                'pod_date': fields.Datetime.now(),
                'arrival_date': fields.Datetime.now(),
            })
```

### `whm_fleet_vehicle.py`

```python
from odoo import fields, models


class WhmFleetVehicle(models.Model):
    _inherit = 'fleet.vehicle'

    truck_location_id = fields.Many2one(
        'stock.location', string='Truck Transit Location',
        domain=[('usage', '=', 'transit')], copy=False,
    )
    current_lpn_ids = fields.One2many(
        'stock.package', 'fleet_vehicle_id',
        string='LPNs On Truck',
        domain=[('is_lpn', '=', True), ('lpn_state', '=', 'on_truck')],
        readonly=True,
    )
    current_lpn_count = fields.Integer(compute='_compute_current_lpn_count')

    def _compute_current_lpn_count(self):
        for vehicle in self:
            vehicle.current_lpn_count = len(vehicle.current_lpn_ids)
```

---

## 7. Phase 4 — Warehouse Capacity Management

### `models/whm_storage_category.py`

```python
from odoo import fields, models


class WhmStorageCategory(models.Model):
    _inherit = 'stock.storage.category'

    max_volume = fields.Float(
        'Max Volume (m³)',
        digits=(10, 4),
        help='Maximum total CBM volume this location category can hold. 0 = unlimited.',
    )
    max_lpn_count = fields.Integer(
        'Max LPN Count',
        help='Maximum number of LPN packages allowed simultaneously. 0 = unlimited.',
    )
```

### `models/whm_location_capacity.py`

```python
from odoo import api, fields, models


class WhmLocationCapacity(models.Model):
    _inherit = 'stock.location'

    # ── Volume Utilization ────────────────────────────────────────────────────

    current_volume = fields.Float(
        'Current Volume (m³)', compute='_compute_whm_capacity', store=True, digits=(10, 4),
    )
    forecast_volume = fields.Float(
        'Forecast Volume (m³)', compute='_compute_whm_capacity', store=True, digits=(10, 4),
    )
    current_lpn_count = fields.Integer(
        'Current LPN Count', compute='_compute_whm_capacity', store=True,
    )

    # ── Utilisation Percentages ───────────────────────────────────────────────

    used_weight_pct = fields.Float(
        'Weight Used (%)', compute='_compute_whm_utilization_pct', store=True, digits=(5, 1),
    )
    used_volume_pct = fields.Float(
        'Volume Used (%)', compute='_compute_whm_utilization_pct', store=True, digits=(5, 1),
    )
    used_lpn_pct = fields.Float(
        'LPN Slots Used (%)', compute='_compute_whm_utilization_pct', store=True, digits=(5, 1),
    )
    capacity_status = fields.Selection(
        selection=[('ok', 'OK'), ('warning', 'Warning'), ('critical', 'Critical')],
        string='Capacity Status',
        compute='_compute_whm_utilization_pct',
        store=True,
    )

    # ────────────────────────────────────────────────────────────────────────
    # Compute — Volume & LPN Count
    # ────────────────────────────────────────────────────────────────────────

    @api.depends(
        'quant_ids.package_id.volume',
        'quant_ids.package_id.is_lpn',
        'incoming_move_line_ids.result_package_id.volume',
        'outgoing_move_line_ids.package_id.volume',
    )
    def _compute_whm_capacity(self):
        for location in self:
            lpn_quants = location.quant_ids.filtered(
                lambda q: q.package_id and q.package_id.is_lpn and q.quantity > 0
            )
            seen_lpn_ids: set[int] = set()
            vol = 0.0
            for quant in lpn_quants:
                if quant.package_id.id not in seen_lpn_ids:
                    seen_lpn_ids.add(quant.package_id.id)
                    vol += quant.package_id.volume or 0.0

            incoming_lpn_vol = sum(
                ml.result_package_id.volume or 0.0
                for ml in location.incoming_move_line_ids
                if ml.result_package_id and ml.result_package_id.is_lpn
                and ml.result_package_id.id not in seen_lpn_ids
                and ml.state not in ('done', 'cancel')
            )
            outgoing_lpn_vol = sum(
                ml.package_id.volume or 0.0
                for ml in location.outgoing_move_line_ids
                if ml.package_id and ml.package_id.is_lpn
                and ml.state not in ('done', 'cancel')
            )

            location.current_volume = vol
            location.forecast_volume = max(0.0, vol + incoming_lpn_vol - outgoing_lpn_vol)
            location.current_lpn_count = len(seen_lpn_ids)

    @api.depends(
        'forecast_weight', 'forecast_volume', 'current_lpn_count',
        'storage_category_id.max_weight',
        'storage_category_id.max_volume',
        'storage_category_id.max_lpn_count',
    )
    def _compute_whm_utilization_pct(self):
        for location in self:
            cat = location.storage_category_id

            weight_pct = 0.0
            if cat and cat.max_weight:
                weight_pct = min(100.0, location.forecast_weight / cat.max_weight * 100)

            volume_pct = 0.0
            if cat and cat.max_volume:
                volume_pct = min(100.0, location.forecast_volume / cat.max_volume * 100)

            lpn_pct = 0.0
            if cat and cat.max_lpn_count:
                lpn_pct = min(100.0, location.current_lpn_count / cat.max_lpn_count * 100)

            location.used_weight_pct = weight_pct
            location.used_volume_pct = volume_pct
            location.used_lpn_pct = lpn_pct

            max_pct = max(weight_pct, volume_pct, lpn_pct)
            if max_pct >= 90.0:
                location.capacity_status = 'critical'
            elif max_pct >= 70.0:
                location.capacity_status = 'warning'
            else:
                location.capacity_status = 'ok'

    # ────────────────────────────────────────────────────────────────────────
    # Override _check_can_be_used — add CBM + LPN count gates
    # ────────────────────────────────────────────────────────────────────────

    def _check_can_be_used(self, product, quantity=0, package=None, location_qty=0):
        """Extend Odoo's capacity check with WHM volume and LPN count gates.

        Calls super() first to preserve all existing weight/product/package checks,
        then adds volume and LPN count validation using storage_category limits.

        Source reference:
          addons/stock/models/stock_location.py L418 — original _check_can_be_used()
          addons/stock/models/product_strategy.py — _get_putaway_location() caller
        """
        if not super()._check_can_be_used(product, quantity, package, location_qty):
            return False

        cat = self.storage_category_id
        if not cat:
            return True

        # Volume check
        if cat.max_volume:
            lpn_volume = package.volume if (package and getattr(package, 'is_lpn', False)) else 0.0
            if self.forecast_volume + lpn_volume > cat.max_volume:
                return False

        # LPN count check
        if cat.max_lpn_count:
            is_lpn = package and getattr(package, 'is_lpn', False)
            if is_lpn and self.current_lpn_count >= cat.max_lpn_count:
                return False

        return True
```

### `models/whm_capacity_snapshot.py`

```python
from odoo import api, fields, models


class WhmCapacitySnapshot(models.Model):
    _name = 'whm.location.capacity.snapshot'
    _description = 'WHM Location Capacity Snapshot'
    _order = 'snapshot_date desc'

    location_id = fields.Many2one('stock.location', required=True, ondelete='cascade', index=True)
    snapshot_date = fields.Datetime(default=fields.Datetime.now, readonly=True)
    weight_pct = fields.Float(digits=(5, 1))
    volume_pct = fields.Float(digits=(5, 1))
    lpn_count = fields.Integer()
    lpn_pct = fields.Float(digits=(5, 1))
    capacity_status = fields.Selection([
        ('ok', 'OK'), ('warning', 'Warning'), ('critical', 'Critical')
    ])

    @api.model
    def _cron_snapshot_capacity(self):
        """Hourly cron: snapshot capacity for all capacity-managed locations."""
        locations = self.env['stock.location'].search([
            ('usage', '=', 'internal'),
            ('storage_category_id', '!=', False),
            ('active', '=', True),
        ])
        if locations:
            self.create([
                {
                    'location_id': loc.id,
                    'weight_pct': loc.used_weight_pct,
                    'volume_pct': loc.used_volume_pct,
                    'lpn_count': loc.current_lpn_count,
                    'lpn_pct': loc.used_lpn_pct,
                    'capacity_status': loc.capacity_status or 'ok',
                }
                for loc in locations
            ])
```

---

## 8. Phase 5 — Auto Racking Algorithm

### `models/whm_auto_rack.py`

```python
from odoo import fields, models


class WhmAutoRackConfig(models.Model):
    _name = 'whm.auto.rack.config'
    _description = 'WHM Auto Racking Configuration'
    _rec_names_search = ['warehouse_id']

    warehouse_id = fields.Many2one('stock.warehouse', required=True, ondelete='cascade')
    putaway_zone_id = fields.Many2one(
        'stock.location',
        string='Putaway Zone',
        required=True,
        domain=[('usage', '=', 'internal')],
        help='Root location from which rack candidates are searched.',
    )
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company',
        related='warehouse_id.company_id',
        store=True,
        index=True,
    )

    _whm_auto_rack_config_uniq = models.UniqueIndex(
        '(warehouse_id) WHERE active IS TRUE',
        'Only one active Auto-Rack config per warehouse is allowed.',
    )
```

**Add `whm_get_rack_suggestion()` to `whm_location_capacity.py`** (method on `stock.location`):

```python
    # ────────────────────────────────────────────────────────────────────────
    # Auto-Racking Algorithm — callable via ORM RPC from OWL
    # ────────────────────────────────────────────────────────────────────────

    @api.model
    def whm_get_rack_suggestion(self, lpn_id: int, putaway_location_id: int | None = None) -> list[dict]:
        """Return the top-3 optimal rack locations for an LPN.

        Algorithm (5 stages):
          1. Candidate pool — internal child locations of the putaway zone, capacity_status != 'critical'
          2. Hard filter — _check_can_be_used() must pass (weight + volume + LPN count + mixing)
          3. Putaway rule pre-filter — flag locations already targeted by matching putaway rules
          4. Multi-factor score:
             S = 0.35*(1-weight_pct) + 0.35*(1-volume_pct) + 0.20*(1-lpn_pct)
                 + consolidation_bonus(0.3) + rule_bonus(0.5) - fill_penalty(0.1)
          5. Return top 3 as JSON-serializable list

        Called from OWL via: env.services.orm.call("stock.location", "whm_get_rack_suggestion", [[], lpn_id])
        """
        lpn = self.env['stock.package'].browse(lpn_id)
        if not lpn.exists() or not lpn.is_lpn:
            return []

        # Resolve putaway zone
        if putaway_location_id:
            zone = self.browse(putaway_location_id)
        else:
            config = self.env['whm.auto.rack.config'].search(
                [('company_id', '=', self.env.company.id), ('active', '=', True)],
                limit=1,
            )
            zone = config.putaway_zone_id if config else self.env.ref(
                'stock.stock_location_stock', raise_if_not_found=False
            )
        if not zone:
            return []

        # Stage 1: Candidate pool
        candidates = self.search([
            ('id', 'child_of', zone.id),
            ('usage', '=', 'internal'),
            ('active', '=', True),
            ('capacity_status', '!=', 'critical'),
        ])

        # Stage 2: Hard filter via _check_can_be_used
        lpn_products = lpn.contained_quant_ids.mapped('product_id')
        valid_candidates = candidates.filtered(
            lambda loc: loc._check_can_be_used(
                product=lpn_products[:1] if lpn_products else self.env['product.product'],
                quantity=0,
                package=lpn,
                location_qty=loc.current_lpn_count,
            )
        )
        if not valid_candidates:
            return []

        # Stage 3: Putaway rule pre-filter
        putaway_preferred_ids: set[int] = set()
        for product in lpn_products:
            putaway_loc = zone._get_putaway_strategy(product, quantity=0, package=lpn)
            if putaway_loc and putaway_loc != zone:
                putaway_preferred_ids.add(putaway_loc.id)

        # Stage 4: Score each candidate
        scored: list[tuple[float, object]] = []
        for loc in valid_candidates:
            cat = loc.storage_category_id
            weight_avail = 1.0 - (loc.used_weight_pct / 100.0) if cat and cat.max_weight else 1.0
            volume_avail = 1.0 - (loc.used_volume_pct / 100.0) if cat and cat.max_volume else 1.0
            lpn_avail = 1.0 - (loc.used_lpn_pct / 100.0) if cat and cat.max_lpn_count else 1.0

            existing_categories = loc.quant_ids.mapped('product_id.categ_id')
            lpn_categories = lpn_products.mapped('categ_id')
            consolidation_bonus = 0.3 if (existing_categories & lpn_categories and not loc.is_empty) else 0.0
            rule_bonus = 0.5 if loc.id in putaway_preferred_ids else 0.0
            fill_penalty = 0.1 if (not loc.is_empty and loc.id not in putaway_preferred_ids) else 0.0

            score = (
                0.35 * weight_avail
                + 0.35 * volume_avail
                + 0.20 * lpn_avail
                + consolidation_bonus
                + rule_bonus
                - fill_penalty
            )
            scored.append((score, loc))

        scored.sort(key=lambda t: t[0], reverse=True)

        return [
            {
                'location_id': loc.id,
                'name': loc.name,
                'complete_name': loc.complete_name,
                'score': round(score * 100, 1),
                'weight_pct': round(loc.used_weight_pct, 1),
                'volume_pct': round(loc.used_volume_pct, 1),
                'lpn_pct': round(loc.used_lpn_pct, 1),
                'capacity_status': loc.capacity_status or 'ok',
                'available_weight_kg': round(cat.max_weight - loc.forecast_weight, 2)
                    if (cat := loc.storage_category_id) and cat.max_weight else None,
                'available_volume_cbm': round(cat.max_volume - loc.forecast_volume, 4)
                    if (cat := loc.storage_category_id) and cat.max_volume else None,
                'available_lpn_slots': (cat.max_lpn_count - loc.current_lpn_count)
                    if (cat := loc.storage_category_id) and cat.max_lpn_count else None,
            }
            for score, loc in scored[:3]
        ]
```

---

## 9. Phase 6 — OWL Barcode Smart Warehouse Frontend

### `static/src/js/whm_barcode_smart_warehouse.js`

```javascript
/** @odoo-module **/

/**
 * WHM Smart Warehouse Barcode — Context-Aware LPN Scanner with Auto-Racking
 *
 * Odoo 19 hook (source-confirmed from barcodes/static/src/barcode_handler_field.js):
 *   useBus(barcode.bus, "barcode_scanned", handler)
 *
 * No stock_barcode addon exists in this repo.
 * Integration is directly at the barcodes service level.
 */

import { Component, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService, useBus } from "@web/core/utils/hooks";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";

const LPN_PREFIXES = ["LPN", "PAL", "BOX"];

// ── Auto-Rack Suggestion Banner ───────────────────────────────────────────────

export class WhmAutoRackBanner extends Component {
    static template = "whm.AutoRackBanner";
    static props = {
        suggestions: Array,
        onConfirm: Function,
        onDismiss: Function,
    };

    statusClass(status) {
        return { ok: "bg-success", warning: "bg-warning text-dark", critical: "bg-danger" }[status] || "bg-secondary";
    }
    formatPct(pct) { return pct ? `${pct.toFixed(1)}%` : "—"; }
}

// ── LPN Action Dialog ─────────────────────────────────────────────────────────

export class WhmSmartLpnDialog extends Component {
    static template = "whm.SmartLpnDialog";
    static components = { Dialog, WhmAutoRackBanner };
    static props = {
        lpn: Object,
        context: String,
        contextId: Number,
        close: Function,
    };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = useState({
            loading: false,
            errorMsg: "",
            rackSuggestions: [],
            rackLoading: false,
            confirmedLocation: null,
        });
    }

    get actions() {
        const { context, lpn } = this.props;
        const isActive = ["active", "in_transit"].includes(lpn.lpn_state);

        const map = {
            wms: [
                { key: "auto_rack", label: _t("Auto-Rack LPN"),         icon: "fa-magic",         highlight: true,  visible: isActive },
                { key: "pack",      label: _t("Pack LPN"),              icon: "fa-box",           highlight: false, visible: true },
                { key: "unpack",    label: _t("Unpack LPN"),            icon: "fa-box-open",      highlight: false, visible: isActive },
                { key: "move",      label: _t("Move LPN"),              icon: "fa-arrows-alt",    highlight: false, visible: isActive },
            ],
            workorder: [
                { key: "consume",   label: _t("Consume Components"),    icon: "fa-cogs",          highlight: false, visible: isActive },
                { key: "pack_fg",   label: _t("Pack Finished Goods"),   icon: "fa-industry",      highlight: false, visible: true },
            ],
            logistics: [
                { key: "load",      label: _t("Load onto Truck"),       icon: "fa-truck-loading", highlight: false, visible: isActive },
                { key: "unload",    label: _t("Deliver / POD"),         icon: "fa-check-circle",  highlight: false, visible: lpn.lpn_state === "on_truck" },
            ],
        };
        return (map[context] || []).filter((a) => a.visible);
    }

    async onAutoRack() {
        this.state.rackLoading = true;
        try {
            const suggestions = await this.orm.call(
                "stock.location",
                "whm_get_rack_suggestion",
                [[], this.props.lpn.id]
            );
            this.state.rackSuggestions = suggestions;
            if (!suggestions.length) {
                this.notification.add(
                    _t("No suitable rack location found. Check capacity settings."),
                    { type: "warning" }
                );
            }
        } catch (e) {
            this.state.errorMsg = e.message || _t("Auto-rack failed.");
        } finally {
            this.state.rackLoading = false;
        }
    }

    onConfirmRackLocation(locationId) {
        const loc = this.state.rackSuggestions.find((s) => s.location_id === locationId);
        this.state.confirmedLocation = loc;
        this.state.rackSuggestions = [];
        this.notification.add(_t("Rack location confirmed: %s", loc?.complete_name), { type: "success" });
        this.orm.call("stock.package", "action_move_lpn_to_location", [[this.props.lpn.id], locationId]);
    }

    async onActionClick(key) {
        if (key === "auto_rack") { return this.onAutoRack(); }
        this.state.loading = true;
        this.state.errorMsg = "";
        try {
            const dispatch = {
                pack:    () => this.action.doAction({ type: "ir.actions.act_window", res_model: "stock.put.in.pack", view_mode: "form", target: "new", context: { default_result_package_id: this.props.lpn.id } }),
                unpack:  () => this.orm.call("stock.package", "action_partial_unpack", [[this.props.lpn.id]]).then((a) => this.action.doAction(a)),
                move:    () => this.orm.call("stock.package", "action_move_lpn", [[this.props.lpn.id]]).then((a) => this.action.doAction(a)),
                consume: () => this.orm.call("mrp.workorder", "action_consume_lpn", [[this.props.contextId], this.props.lpn.id]),
                pack_fg: () => this.orm.call("mrp.workorder", "action_pack_finished_goods", [[this.props.contextId]]),
                load:    () => this.orm.call("stock.picking.batch", "action_load_lpn", [[this.props.contextId], this.props.lpn.id]),
                unload:  () => this.action.doAction({ type: "ir.actions.act_window", res_model: "whm.pod.wizard", view_mode: "form", target: "new", context: { default_lpn_id: this.props.lpn.id, default_batch_id: this.props.contextId } }),
            };
            await dispatch[key]?.();
            this.props.close();
        } catch (e) {
            this.state.errorMsg = e.message || _t("Action failed.");
        } finally {
            this.state.loading = false;
        }
    }

    stateClass(state) {
        return { draft: "bg-secondary", active: "bg-success", in_transit: "bg-info",
                 on_truck: "bg-primary", shipped: "bg-warning text-dark", empty: "bg-danger" }[state] || "bg-secondary";
    }
    formatState(state) {
        return { draft: "Draft", active: "Active", in_transit: "In Transit",
                 on_truck: "On Truck", shipped: "Shipped", empty: "Empty" }[state] || state;
    }
    contextLabel(ctx) {
        return { wms: "Warehouse / Inventory", workorder: "Shop Floor / Workorder",
                 logistics: "Logistics / Truck Loading" }[ctx] || ctx;
    }
}

// ── Global Barcode Handler (Systray) ──────────────────────────────────────────

export class WhmSmartBarcodeHandler extends Component {
    static template = "whm.SmartBarcodeHandler";
    static props = {};

    setup() {
        this.barcode = useService("barcode");
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.router = useService("router");

        // Confirmed Odoo 19 hook pattern from:
        // addons/barcodes/static/src/barcode_handler_field.js
        useBus(this.barcode.bus, "barcode_scanned", this._onBarcodeScanned.bind(this));
    }

    _isLpnBarcode(barcode) {
        return LPN_PREFIXES.some((p) => barcode.toUpperCase().startsWith(p));
    }

    _detectContext() {
        const model = this.router.current?.params?.model || "";
        if (["stock.picking", "stock.quant", "stock.package"].includes(model))
            return { type: "wms", recordId: this.router.current?.params?.id };
        if (model === "mrp.workorder")
            return { type: "workorder", recordId: this.router.current?.params?.id };
        if (model === "stock.picking.batch")
            return { type: "logistics", recordId: this.router.current?.params?.id };
        return null;
    }

    async _onBarcodeScanned({ detail: { barcode } }) {
        if (!this._isLpnBarcode(barcode)) return;

        const context = this._detectContext();
        if (!context) return;

        const [lpn] = await this.orm.searchRead(
            "stock.package",
            [["name", "=", barcode], ["is_lpn", "=", true]],
            ["id", "name", "lpn_state", "location_id", "gross_weight", "volume", "capacity_status"],
            { limit: 1 }
        );

        if (lpn?.location_id) {
            const [loc] = await this.orm.read("stock.location", [lpn.location_id[0]], ["complete_name"]);
            if (loc) lpn.location_name = loc.complete_name;
        }

        this.dialog.add(WhmSmartLpnDialog, {
            lpn: lpn || { id: null, name: barcode, lpn_state: "draft" },
            context: context.type,
            contextId: Number(context.recordId) || 0,
        });
    }
}

registry.category("systray").add("whm.smart_barcode", {
    Component: WhmSmartBarcodeHandler,
    sequence: 1,
});
```

### `static/src/xml/whm_barcode_smart_warehouse.xml`

```xml
<?xml version="1.0" encoding="UTF-8"?>
<templates xml:space="preserve">

    <!-- Invisible systray mount-point -->
    <t t-name="whm.SmartBarcodeHandler"><t t-if="false"/></t>

    <!-- Auto-Rack Suggestion Banner -->
    <t t-name="whm.AutoRackBanner">
        <div class="whm-rack-banner card border-primary mb-3">
            <div class="card-header bg-primary text-white d-flex align-items-center gap-2">
                <i class="fa fa-magic fa-lg"/>
                <strong>Auto-Rack Suggestions</strong>
            </div>
            <div class="card-body p-0">
                <t t-foreach="props.suggestions" t-as="loc" t-key="loc.location_id">
                    <div class="d-flex align-items-center p-3 border-bottom">
                        <div class="me-3 text-center" style="min-width:42px">
                            <span class="badge bg-primary rounded-circle fs-6" t-esc="loc_index + 1"/>
                            <div class="small text-muted mt-1">Score</div>
                            <div class="fw-bold text-primary" t-esc="loc.score"/>
                        </div>
                        <div class="flex-grow-1">
                            <div class="fw-semibold" t-esc="loc.complete_name"/>
                            <div class="d-flex gap-3 mt-1 small">
                                <span t-if="loc.available_weight_kg !== null">
                                    <i class="fa fa-weight text-muted me-1"/>
                                    <t t-esc="loc.available_weight_kg"/> kg free
                                </span>
                                <span t-if="loc.available_volume_cbm !== null">
                                    <i class="fa fa-cube text-muted me-1"/>
                                    <t t-esc="loc.available_volume_cbm"/> m³ free
                                </span>
                                <span t-if="loc.available_lpn_slots !== null">
                                    <i class="fa fa-layer-group text-muted me-1"/>
                                    <t t-esc="loc.available_lpn_slots"/> slots free
                                </span>
                            </div>
                            <div class="mt-2 d-flex gap-2">
                                <div class="flex-grow-1">
                                    <div class="small text-muted">Weight</div>
                                    <div class="progress" style="height:6px">
                                        <div class="progress-bar bg-info"
                                             t-att-style="'width:' + loc.weight_pct + '%'"/>
                                    </div>
                                </div>
                                <div class="flex-grow-1">
                                    <div class="small text-muted">Volume</div>
                                    <div class="progress" style="height:6px">
                                        <div class="progress-bar bg-warning"
                                             t-att-style="'width:' + loc.volume_pct + '%'"/>
                                    </div>
                                </div>
                                <div class="flex-grow-1">
                                    <div class="small text-muted">LPN</div>
                                    <div class="progress" style="height:6px">
                                        <div class="progress-bar bg-success"
                                             t-att-style="'width:' + loc.lpn_pct + '%'"/>
                                    </div>
                                </div>
                            </div>
                        </div>
                        <button class="btn btn-success btn-sm ms-3"
                                t-on-click="() => props.onConfirm(loc.location_id)">
                            <i class="fa fa-check me-1"/>Rack Here
                        </button>
                    </div>
                </t>
            </div>
            <div class="card-footer text-end">
                <button class="btn btn-link btn-sm text-muted" t-on-click="props.onDismiss">Dismiss</button>
            </div>
        </div>
    </t>

    <!-- Main Smart LPN Dialog -->
    <t t-name="whm.SmartLpnDialog">
        <Dialog t-props="{ title: 'LPN: ' + props.lpn.name, size: 'md' }">
            <div class="whm-smart-dialog">

                <!-- LPN Status Card -->
                <div class="card mb-3">
                    <div class="card-body">
                        <div class="d-flex justify-content-between align-items-center">
                            <div>
                                <h5 class="fw-bold mb-0" t-esc="props.lpn.name"/>
                                <small class="text-muted" t-esc="props.lpn.location_name || 'Location unknown'"/>
                            </div>
                            <span t-attf-class="badge #{stateClass(props.lpn.lpn_state)} fs-6"
                                  t-esc="formatState(props.lpn.lpn_state)"/>
                        </div>
                        <div class="mt-2 d-flex gap-3 text-muted small">
                            <span t-if="props.lpn.gross_weight">
                                <i class="fa fa-weight me-1"/><t t-esc="props.lpn.gross_weight"/> kg
                            </span>
                            <span t-if="props.lpn.volume">
                                <i class="fa fa-cube me-1"/><t t-esc="props.lpn.volume"/> m³
                            </span>
                        </div>
                    </div>
                </div>

                <!-- Capacity Critical Alert -->
                <div t-if="props.lpn.capacity_status === 'critical'"
                     class="alert alert-danger d-flex align-items-center gap-2 py-2 mb-3">
                    <i class="fa fa-exclamation-triangle fa-lg"/>
                    <span>Current location is at <strong>critical capacity</strong>.
                          Use Auto-Rack to find a better location.</span>
                </div>

                <!-- Auto-Rack Banner -->
                <WhmAutoRackBanner
                    t-if="state.rackSuggestions.length"
                    suggestions="state.rackSuggestions"
                    onConfirm.bind="onConfirmRackLocation"
                    onDismiss="() => { state.rackSuggestions = []; }"
                />

                <!-- Confirmed Location -->
                <div t-if="state.confirmedLocation"
                     class="alert alert-success d-flex align-items-center gap-2 py-2 mb-3">
                    <i class="fa fa-check-circle fa-lg"/>
                    <span>Rack location set: <strong t-esc="state.confirmedLocation.complete_name"/></span>
                </div>

                <!-- Context Label -->
                <div class="text-uppercase text-muted small fw-semibold mb-2">
                    <i class="fa fa-tag me-1"/><t t-esc="contextLabel(props.context)"/>
                </div>

                <!-- Error -->
                <div t-if="state.errorMsg" class="alert alert-danger py-2" t-esc="state.errorMsg"/>

                <!-- Action Buttons -->
                <div class="d-grid gap-2">
                    <t t-foreach="actions" t-as="action" t-key="action.key">
                        <button
                            t-attf-class="btn #{action.highlight ? 'btn-warning' : 'btn-primary'} btn-lg d-flex align-items-center justify-content-center gap-2"
                            t-att-disabled="state.loading or state.rackLoading"
                            t-on-click="() => onActionClick(action.key)"
                        >
                            <i t-if="action.key === 'auto_rack' and state.rackLoading"
                               class="fa fa-spinner fa-spin"/>
                            <i t-else="" t-attf-class="fa #{action.icon}"/>
                            <t t-esc="action.label"/>
                        </button>
                    </t>
                </div>

                <!-- Loading Spinner -->
                <div t-if="state.loading" class="text-center mt-3">
                    <i class="fa fa-spinner fa-spin fa-2x text-primary"/>
                </div>

            </div>
        </Dialog>
    </t>

</templates>
```

---

## 10. Security & Access Rights

### `security/whm_security.xml`

```xml
<?xml version="1.0" encoding="utf-8"?>
<odoo>
    <record id="group_whm_driver" model="res.groups">
        <field name="name">WHM Driver</field>
        <field name="category_id" ref="base.module_category_inventory_inventory"/>
        <field name="comment">Can scan and confirm LPN deliveries (POD) from truck.</field>
    </record>

    <record id="group_whm_operator" model="res.groups">
        <field name="name">WHM Operator</field>
        <field name="category_id" ref="base.module_category_inventory_inventory"/>
        <field name="implied_ids" eval="[(4, ref('stock.group_tracking_lot'))]"/>
        <field name="comment">Can perform pack/unpack/move LPN operations in the warehouse.</field>
    </record>

    <record id="group_whm_manufacturing" model="res.groups">
        <field name="name">WHM Manufacturing Worker</field>
        <field name="category_id" ref="base.module_category_manufacturing_manufacturing"/>
        <field name="implied_ids" eval="[(4, ref('whm.group_whm_operator'))]"/>
        <field name="comment">Can consume LPN components and pack finished goods at work centers.</field>
    </record>

    <record id="group_whm_manager" model="res.groups">
        <field name="name">WHM Manager</field>
        <field name="category_id" ref="base.module_category_inventory_inventory"/>
        <field name="implied_ids" eval="[
            (4, ref('whm.group_whm_operator')),
            (4, ref('whm.group_whm_manufacturing')),
            (4, ref('whm.group_whm_driver')),
            (4, ref('stock.group_stock_manager'))
        ]"/>
        <field name="comment">Full WHM access: LPN management, logistics trips, capacity config, auto-rack, cycle counts.</field>
    </record>
</odoo>
```

### `security/ir.model.access.csv`

```csv
id,name,model_id:id,group_id:id,perm_read,perm_write,perm_create,perm_unlink
# ── stock.package (LPN) ───────────────────────────────────────────────────────
whm_lpn_driver,LPN driver read,model_stock_package,whm.group_whm_driver,1,0,0,0
whm_lpn_operator,LPN operator,model_stock_package,whm.group_whm_operator,1,1,1,0
whm_lpn_manager,LPN manager,model_stock_package,whm.group_whm_manager,1,1,1,1
# ── stock.storage.category (capacity fields) ──────────────────────────────────
whm_storage_category_operator,Storage category operator read,model_stock_storage_category,whm.group_whm_operator,1,0,0,0
whm_storage_category_manager,Storage category manager,model_stock_storage_category,whm.group_whm_manager,1,1,1,1
# ── stock.picking.batch (Logistics Trip) ─────────────────────────────────────
whm_batch_driver,Batch trip driver,model_stock_picking_batch,whm.group_whm_driver,1,1,0,0
whm_batch_operator,Batch trip operator,model_stock_picking_batch,whm.group_whm_operator,1,1,1,0
whm_batch_manager,Batch trip manager,model_stock_picking_batch,whm.group_whm_manager,1,1,1,1
# ── fleet.vehicle (Truck) ─────────────────────────────────────────────────────
whm_vehicle_driver,Fleet vehicle driver read,model_fleet_vehicle,whm.group_whm_driver,1,0,0,0
whm_vehicle_manager,Fleet vehicle manager,model_fleet_vehicle,whm.group_whm_manager,1,1,0,0
# ── mrp.workorder ─────────────────────────────────────────────────────────────
whm_workorder_mfg,Workorder manufacturing worker,model_mrp_workorder,whm.group_whm_manufacturing,1,1,0,0
whm_workorder_manager,Workorder manager,model_mrp_workorder,whm.group_whm_manager,1,1,1,1
# ── whm.auto.rack.config ─────────────────────────────────────────────────────
whm_auto_rack_config_operator,Auto rack config read,model_whm_auto_rack_config,whm.group_whm_operator,1,0,0,0
whm_auto_rack_config_manager,Auto rack config manager,model_whm_auto_rack_config,whm.group_whm_manager,1,1,1,1
# ── whm.location.capacity.snapshot ───────────────────────────────────────────
whm_capacity_snapshot_operator,Capacity snapshot read,model_whm_location_capacity_snapshot,whm.group_whm_operator,1,0,0,0
whm_capacity_snapshot_manager,Capacity snapshot manager,model_whm_location_capacity_snapshot,whm.group_whm_manager,1,1,1,1
# ── whm wizards ───────────────────────────────────────────────────────────────
whm_unpack_wizard_operator,Unpack wizard,model_whm_unpack_wizard,whm.group_whm_operator,1,1,1,1
whm_unpack_wizard_driver,Unpack wizard driver,model_whm_unpack_wizard,whm.group_whm_driver,1,1,1,1
whm_move_wizard_operator,Move wizard,model_whm_move_wizard,whm.group_whm_operator,1,1,1,1
# ── whm.cycle.count ───────────────────────────────────────────────────────────
whm_cycle_count_operator,Cycle count operator,model_whm_cycle_count,whm.group_whm_operator,1,1,1,0
whm_cycle_count_manager,Cycle count manager,model_whm_cycle_count,whm.group_whm_manager,1,1,1,1
whm_cycle_count_line_operator,Cycle count line operator,model_whm_cycle_count_line,whm.group_whm_operator,1,1,1,0
whm_cycle_count_line_manager,Cycle count line manager,model_whm_cycle_count_line,whm.group_whm_manager,1,1,1,1
```

---

## 11. Data Files

### `data/whm_sequences.xml`

```xml
<?xml version="1.0" encoding="utf-8"?>
<odoo>
    <record id="seq_whm_lpn_auto" model="ir.sequence">
        <field name="name">WHM LPN Auto Sequence</field>
        <field name="code">whm.lpn.auto</field>
        <field name="prefix">LPN</field>
        <field name="padding">8</field>
        <field name="company_id" eval="False"/>
    </record>
</odoo>
```

### `data/whm_cron.xml`

```xml
<?xml version="1.0" encoding="utf-8"?>
<odoo>
    <record id="ir_cron_whm_capacity_snapshot" model="ir.cron">
        <field name="name">WHM: Hourly Capacity Snapshot</field>
        <field name="model_id" ref="whm.model_whm_location_capacity_snapshot"/>
        <field name="state">code</field>
        <field name="code">model._cron_snapshot_capacity()</field>
        <field name="interval_number">1</field>
        <field name="interval_type">hours</field>
        <field name="numbercall">-1</field>
        <field name="active">True</field>
    </record>
</odoo>
```

---

## 12. Implementation Sequence

```
Phase 1 — Core LPN (WMS)
  whm_lpn.py + whm_sequences.xml + security + basic lpn views
  Validate: odoo-bin -d <db> -i whm --stop-after-init
  Test: Create LPN, activate, check name auto-sequence

Phase 2 — Pack/Unpack Wizards
  whm_unpack_wizard.py + whm_move_wizard.py + wizard views
  Test: Open receipt, pack move lines into LPN, unpack, move

Phase 3 — Capacity Management
  whm_storage_category.py + whm_location_capacity.py + whm_capacity_snapshot.py
  whm_cron.xml + storage_category_views.xml + location_capacity_views.xml
  Test: Add max_volume + max_lpn_count to storage category,
        assign to rack, verify used_weight_pct / used_volume_pct compute

Phase 4 — Auto Racking
  whm_auto_rack.py + whm_get_rack_suggestion() in whm_location_capacity.py
  Test: Call stock.location.whm_get_rack_suggestion(lpn_id) from Odoo shell,
        verify ranked list with scores

Phase 5 — MRP Integration
  whm_workorder.py + workorder views
  Test: Open workorder, scan LPN as component, consume, pack FG

Phase 6 — Logistics / Truck
  whm_batch_logistics.py + whm_fleet_vehicle.py + batch views
  Test: Create batch, assign vehicle, load LPN, depart, deliver POD

Phase 7 — OWL Barcode Frontend
  whm_barcode_smart_warehouse.js + whm_barcode_smart_warehouse.xml
  Test: Scan LPN barcode in WMS picking → dialog opens → Auto-Rack button →
        banner shows top-3 locations → confirm → LPN moves
```

---

## 13. Verification Plan

| Step | Command / Action | Expected Result |
|---|---|---|
| Module install | `odoo-bin -d <db> -i whm --stop-after-init` | No errors, all models created |
| Storage category | Add `max_volume=2.5`, `max_lpn_count=10` to a category | New fields save and display |
| Location capacity | Assign category to rack, place quants | `used_weight_pct`, `used_volume_pct`, `current_lpn_count` compute correctly |
| Capacity gate | Push capacity > 90% | `capacity_status = 'critical'` |
| _check_can_be_used | Try putaway to full rack | Method returns `False`, location skipped |
| Auto-rack RPC | `env['stock.location'].whm_get_rack_suggestion(lpn.id)` | Returns list of 3 dicts with score, pct, slots |
| Barcode scan (WMS) | Scan LPN prefix in stock.picking view | `WhmSmartLpnDialog` opens |
| Auto-Rack button | Click Auto-Rack in dialog | `WhmAutoRackBanner` renders with progress bars |
| Confirm rack | Click "Rack Here" | LPN moves, green confirmation shows |
| Capacity snapshot cron | Trigger `_cron_snapshot_capacity()` manually | `whm.location.capacity.snapshot` records created |

---

## 14. Key Decisions & Guardrails

| Decision | Rationale (source-grounded) |
|---|---|
| `_inherit stock.package` not `whm.lpn` | `stock.quant.package_id`, `stock.move.line.package_id/result_package_id`, putaway rules, barcode rules all bind to `stock.package` by FK |
| `_inherit stock.storage.category` for capacity | Keeps `_check_can_be_used()` chain intact; existing putaway rules and location forms already reference this model |
| `super()._check_can_be_used()` override | All 4 putaway call sites in `stock.move` flow through it — confirmed at `stock_location.py` L418 |
| `@api.model whm_get_rack_suggestion()` | Directly callable via ORM RPC from OWL with `orm.call("stock.location", ...)` — no extra HTTP controller |
| `useBus(barcode.bus, "barcode_scanned", handler)` | Confirmed Odoo 19 source pattern from `addons/barcodes/static/src/barcode_handler_field.js` — NOT `window.addEventListener` |
| Systray registration for barcode handler | Systray components mount once per session and survive view navigation — correct mount point for global scanner |
| `stock.picking.batch` as "truck trip" | `stock_fleet` addon (present in this repo) already adds `vehicle_id` (fleet.vehicle) and `dock_id` to batch — WHM extends on top |
| Transit location per vehicle | `stock.location.usage = 'transit'` is correct Odoo type for in-transit inventory — one per vehicle enables quant-level truck visibility |
| Auto-rack scoring weights (0.35/0.35/0.20) | Weight and volume are primary constraints; LPN count is secondary. Consolidation bonus promotes SKU grouping per bin |
| **Out of scope this phase** | Volume on non-LPN packages, 3D warehouse visualization, camera-based barcode scanning, multi-step rack confirmation workflow |
