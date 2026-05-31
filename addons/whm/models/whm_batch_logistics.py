# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Logistics extension: LPN loading/unloading on trucks via stock.picking.batch.

stock_fleet (addons/stock_fleet/) already adds vehicle_id (fleet.vehicle) and
dock_id (stock.location) to stock.picking.batch. WHM extends on top of this.
"""
from odoo import api, fields, models
from odoo.exceptions import UserError


class WhmPickingBatch(models.Model):
    _inherit = 'stock.picking.batch'

    # ── LPN Manifest ──────────────────────────────────────────────────────────

    lpn_ids = fields.Many2many(
        'stock.package',
        'whm_batch_lpn_rel',
        'batch_id',
        'lpn_id',
        string='Loaded LPNs',
        domain=[('is_lpn', '=', True)],
        copy=False,
    )
    lpn_count = fields.Integer('LPN Count', compute='_compute_lpn_count', store=True)
    lpn_total_weight = fields.Float(
        'Total LPN Weight (kg)',
        compute='_compute_lpn_totals',
        store=True,
        digits='Stock Weight',
    )
    lpn_total_volume = fields.Float(
        'Total LPN Volume (m³)',
        compute='_compute_lpn_totals',
        store=True,
        digits=(10, 4),
    )

    # ── Truck Transit Location ────────────────────────────────────────────────

    truck_location_id = fields.Many2one(
        'stock.location',
        string='Truck Transit Location',
        domain=[('usage', '=', 'transit')],
        copy=False,
        help='Auto-created virtual transit location for this vehicle.',
    )

    # ── Trip Timestamps & POD ─────────────────────────────────────────────────

    departure_date = fields.Datetime('Departure Date', copy=False)
    arrival_date = fields.Datetime('Arrival Date', copy=False)
    pod_signed = fields.Boolean('POD Confirmed', default=False, copy=False)
    pod_date = fields.Datetime('POD Date', readonly=True, copy=False)
    pod_notes = fields.Text('Delivery Notes', copy=False)

    # ────────────────────────────────────────────────────────────────────────
    # Computed
    # ────────────────────────────────────────────────────────────────────────

    @api.depends('lpn_ids')
    def _compute_lpn_count(self):
        for batch in self:
            batch.lpn_count = len(batch.lpn_ids)

    @api.depends('lpn_ids.gross_weight', 'lpn_ids.volume')
    def _compute_lpn_totals(self):
        for batch in self:
            batch.lpn_total_weight = sum(batch.lpn_ids.mapped('gross_weight'))
            batch.lpn_total_volume = sum(batch.lpn_ids.mapped('volume'))

    # ────────────────────────────────────────────────────────────────────────
    # Truck Location Management
    # ────────────────────────────────────────────────────────────────────────

    def _get_or_create_truck_location(self):
        """Return (or create) the virtual transit location for this batch's vehicle."""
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
            'active': True,
        })
        fleet_ext.truck_location_id = location
        return location

    # ────────────────────────────────────────────────────────────────────────
    # LPN Loading
    # ────────────────────────────────────────────────────────────────────────

    def action_load_lpn(self, lpn_id):
        """Load one LPN onto this truck trip and transition its state to 'on_truck'."""
        self.ensure_one()
        if self.state not in ('in_progress', 'done'):
            raise UserError('The trip must be confirmed before loading LPNs.')
        lpn = self.env['stock.package'].browse(lpn_id)
        if not lpn.is_lpn:
            raise UserError(f'{lpn.name} is not an LPN.')
        if lpn.lpn_state not in ('active', 'in_transit'):
            raise UserError(f'LPN {lpn.name} is not available for loading (state: {lpn.lpn_state}).')

        truck_location = self._get_or_create_truck_location()
        self.truck_location_id = truck_location
        lpn.action_set_on_truck(vehicle_id=self.vehicle_id.id, batch_id=self.id)
        self.lpn_ids = [fields.Command.link(lpn.id)]

    # ────────────────────────────────────────────────────────────────────────
    # Trip Departure
    # ────────────────────────────────────────────────────────────────────────

    def action_depart(self):
        """Mark trip as departed. Ensure truck location exists; set LPNs in_transit."""
        self.ensure_one()
        if not self.lpn_ids:
            raise UserError('No LPNs loaded. Load at least one LPN before departing.')
        # Ensure truck transit location is created and linked
        truck_loc = self._get_or_create_truck_location()
        self.truck_location_id = truck_loc
        lpn_names = ', '.join(self.lpn_ids.mapped('name'))
        self.write({'departure_date': fields.Datetime.now()})
        self.lpn_ids.action_set_in_transit()
        self.message_post(
            body=(
                f'<b>Trip Departed</b><br/>'
                f'Truck location: {truck_loc.complete_name}<br/>'
                f'LPNs in transit: {lpn_names}'
            ),
            message_type='notification',
        )

    # ────────────────────────────────────────────────────────────────────────
    # LPN Unloading / Proof of Delivery
    # ────────────────────────────────────────────────────────────────────────

    def action_unload_lpn(self, lpn_id, notes=''):
        """Unload an LPN at customer site — Proof of Delivery."""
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

    # ────────────────────────────────────────────────────────────────────────
    # UI Wizard Openers
    # ────────────────────────────────────────────────────────────────────────

    def action_open_load_lpn_wizard(self):
        """Open the Load LPN wizard for scanning/entering an LPN onto this trip."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': f'Load LPN — {self.name}',
            'res_model': 'whm.load.lpn.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_batch_id': self.id},
        }

    def action_open_unload_lpn_wizard(self):
        """Open the Unload LPN / POD wizard for confirming delivery of an LPN."""
        self.ensure_one()
        on_truck = self.lpn_ids.filtered(lambda l: l.lpn_state == 'on_truck')
        if not on_truck:
            raise UserError('No LPNs are currently loaded on this trip.')
        return {
            'type': 'ir.actions.act_window',
            'name': f'Unload LPN — {self.name}',
            'res_model': 'whm.unload.lpn.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_batch_id': self.id},
        }
