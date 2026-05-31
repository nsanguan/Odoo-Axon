# Part of WHM. See LICENSE file for full copyright and licensing details.
"""LPN (License Plate Number) management — extends stock.package.

All native inventory operations (quant tracking, reservation, putaway,
barcode scanning, move lines, picking flows) remain intact because
stock.quant.package_id already points to stock.package.
"""
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
import logging

_logger = logging.getLogger(__name__)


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
    last_state_change = fields.Datetime('Last State Change', readonly=True, copy=False)

    # ── Stale Detection ───────────────────────────────────────────────────────

    days_in_state = fields.Integer(
        'Days in Current State',
        compute='_compute_days_in_state',
        store=False,
        help='Days since last state change.',
    )
    is_stale = fields.Boolean(
        'Stale',
        compute='_compute_days_in_state',
        store=False,
        help='True if LPN has been in active/in_transit state for more than 7 days.',
    )

    # ── LPN Nesting (Pallet → Carton → Each) ─────────────────────────────────

    parent_lpn_id = fields.Many2one(
        'stock.package',
        string='Parent LPN (Pallet)',
        domain=[('is_lpn', '=', True)],
        index='btree_not_null',
        copy=False,
        help='Outer LPN that this LPN is nested inside (e.g. carton on a pallet).',
    )
    child_lpn_ids = fields.One2many(
        'stock.package',
        'parent_lpn_id',
        string='Nested LPNs',
        domain=[('is_lpn', '=', True)],
    )
    child_lpn_count = fields.Integer(
        'Nested LPN Count',
        compute='_compute_child_lpn_count',
        store=True,
    )

    # ────────────────────────────────────────────────────────────────────────
    # Constraints / Indexes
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

    def _compute_days_in_state(self):
        now = fields.Datetime.now()
        for lpn in self:
            ref = lpn.last_state_change or lpn.create_date or now
            delta = max(0, (now - ref).days) if ref else 0
            lpn.days_in_state = delta
            lpn.is_stale = (
                lpn.lpn_state in ('active', 'in_transit') and delta > 7
            )

    @api.depends('child_lpn_ids')
    def _compute_child_lpn_count(self):
        for lpn in self:
            lpn.child_lpn_count = len(lpn.child_lpn_ids)

    @api.constrains('tare_weight', 'volume')
    def _check_physical_dims(self):
        for lpn in self:
            if lpn.tare_weight < 0:
                raise UserError(f'LPN {lpn.name}: Tare weight cannot be negative.')
            if lpn.volume < 0:
                raise UserError(f'LPN {lpn.name}: Volume cannot be negative.')

    # ────────────────────────────────────────────────────────────────────────
    # ORM overrides
    # ────────────────────────────────────────────────────────────────────────

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('is_lpn') and not vals.get('name'):
                vals['name'] = self.env['ir.sequence'].next_by_code('whm.lpn.auto') or '/'
                vals.setdefault('lpn_state', 'draft')
        return super().create(vals_list)

    # ────────────────────────────────────────────────────────────────────────
    # State transitions
    # ────────────────────────────────────────────────────────────────────────

    def action_activate(self):
        now = fields.Datetime.now()
        self.filtered(lambda l: l.lpn_state == 'draft').write({
            'lpn_state': 'active',
            'last_state_change': now,
        })

    def action_set_on_truck(self, vehicle_id, batch_id):
        self.write({
            'lpn_state': 'on_truck',
            'fleet_vehicle_id': vehicle_id,
            'batch_id': batch_id,
            'last_move_date': fields.Datetime.now(),
            'last_state_change': fields.Datetime.now(),
        })

    def action_set_in_transit(self):
        now = fields.Datetime.now()
        self.filtered(
            lambda l: l.lpn_state in ('active', 'on_truck')
        ).write({'lpn_state': 'in_transit', 'last_move_date': now, 'last_state_change': now})

    def action_ship(self):
        now = fields.Datetime.now()
        self.filtered(
            lambda l: l.lpn_state in ('on_truck', 'in_transit')
        ).write({
            'lpn_state': 'shipped',
            'fleet_vehicle_id': False,
            'batch_id': False,
            'last_move_date': now,
            'last_state_change': now,
        })

    # ────────────────────────────────────────────────────────────────────────
    # Pack operations
    # ────────────────────────────────────────────────────────────────────────

    def action_open_pack_wizard(self):
        self.ensure_one()
        if self.lpn_state == 'shipped':
            raise UserError(f'LPN {self.name} has been shipped and cannot accept new contents.')
        return {
            'type': 'ir.actions.act_window',
            'name': f'Pack into {self.name}',
            'res_model': 'whm.pack.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_lpn_id': self.id},
        }

    # ────────────────────────────────────────────────────────────────────────
    # Unpack operations
    # ────────────────────────────────────────────────────────────────────────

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
            _logger.info('LPN %s fully unpacked to %s', lpn.name, lpn.location_id.complete_name)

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

    # ────────────────────────────────────────────────────────────────────────
    # Move operations
    # ────────────────────────────────────────────────────────────────────────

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

    def action_move_lpn_to_location(self, location_id):
        """Direct location assignment — called from Auto-Rack OWL confirmation."""
        self.ensure_one()
        dest = self.env['stock.location'].browse(location_id)
        if not dest.exists():
            raise UserError('Target location not found.')
        self.contained_quant_ids.write({'location_id': location_id})
        self.write({'last_move_date': fields.Datetime.now()})
        _logger.info('LPN %s moved to location %s', self.name, dest.complete_name)

    # ────────────────────────────────────────────────────────────────────────
    # Merge & Split
    # ────────────────────────────────────────────────────────────────────────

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
    # Smart Button Navigation
    # ────────────────────────────────────────────────────────────────────────

    def action_open_batch(self):
        """Open the batch/trip this LPN is loaded on."""
        self.ensure_one()
        if not self.batch_id:
            raise UserError('This LPN is not assigned to a trip.')
        return {
            'type': 'ir.actions.act_window',
            'name': 'Logistics Trip',
            'res_model': 'stock.picking.batch',
            'view_mode': 'form',
            'res_id': self.batch_id.id,
        }

    def action_open_vehicle(self):
        """Open the fleet vehicle this LPN is loaded on."""
        self.ensure_one()
        if not self.fleet_vehicle_id:
            raise UserError('This LPN is not assigned to a vehicle.')
        return {
            'type': 'ir.actions.act_window',
            'name': 'Vehicle',
            'res_model': 'fleet.vehicle',
            'view_mode': 'form',
            'res_id': self.fleet_vehicle_id.id,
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

    def _get_contents_summary(self):
        lines = []
        for quant in self.contained_quant_ids:
            lot = f' [{quant.lot_id.name}]' if quant.lot_id else ''
            lines.append(
                f'{quant.product_id.display_name}{lot}: '
                f'{quant.quantity} {quant.product_uom_id.name}'
            )
        return '<br/>'.join(lines) or 'No contents'
