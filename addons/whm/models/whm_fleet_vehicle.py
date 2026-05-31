# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Fleet vehicle extension: truck transit location + capacity limits."""
from odoo import api, fields, models
from odoo.exceptions import UserError


class WhmFleetVehicle(models.Model):
    _inherit = 'fleet.vehicle'

    truck_location_id = fields.Many2one(
        'stock.location',
        string='Truck Transit Location',
        domain=[('usage', '=', 'transit')],
        copy=False,
        help='Auto-created virtual transit location for LPN tracking on this vehicle.',
    )
    current_lpn_ids = fields.One2many(
        'stock.package',
        'fleet_vehicle_id',
        string='LPNs On Truck',
        domain=[('is_lpn', '=', True), ('lpn_state', '=', 'on_truck')],
        readonly=True,
    )
    current_lpn_count = fields.Integer(
        'LPNs Loaded',
        compute='_compute_current_lpn_count',
    )

    # ── Capacity Limits ───────────────────────────────────────────────────────

    max_load_weight = fields.Float(
        'Max Load Weight (kg)',
        digits='Stock Weight',
        help='Maximum total gross weight this vehicle can carry. 0 = unlimited.',
    )
    max_load_volume = fields.Float(
        'Max Load Volume (m³)',
        digits=(10, 4),
        help='Maximum total LPN volume this vehicle can carry. 0 = unlimited.',
    )
    current_load_weight = fields.Float(
        'Current Load Weight (kg)',
        compute='_compute_current_load',
        digits='Stock Weight',
    )
    current_load_volume = fields.Float(
        'Current Load Volume (m³)',
        compute='_compute_current_load',
        digits=(10, 4),
    )
    load_weight_pct = fields.Float(
        'Weight Load %',
        compute='_compute_current_load',
        digits=(5, 1),
    )
    load_volume_pct = fields.Float(
        'Volume Load %',
        compute='_compute_current_load',
        digits=(5, 1),
    )
    is_overloaded = fields.Boolean(
        'Overloaded',
        compute='_compute_current_load',
        help='True when vehicle exceeds max weight or volume.',
    )

    def _compute_current_lpn_count(self):
        for vehicle in self:
            vehicle.current_lpn_count = len(vehicle.current_lpn_ids)

    @api.depends('current_lpn_ids', 'current_lpn_ids.gross_weight', 'current_lpn_ids.volume',
                 'max_load_weight', 'max_load_volume')
    def _compute_current_load(self):
        for vehicle in self:
            total_w = sum(vehicle.current_lpn_ids.mapped('gross_weight'))
            total_v = sum(vehicle.current_lpn_ids.mapped('volume'))
            vehicle.current_load_weight = total_w
            vehicle.current_load_volume = total_v
            vehicle.load_weight_pct = (
                (total_w / vehicle.max_load_weight * 100)
                if vehicle.max_load_weight else 0.0
            )
            vehicle.load_volume_pct = (
                (total_v / vehicle.max_load_volume * 100)
                if vehicle.max_load_volume else 0.0
            )
            vehicle.is_overloaded = bool(
                (vehicle.max_load_weight and total_w > vehicle.max_load_weight)
                or (vehicle.max_load_volume and total_v > vehicle.max_load_volume)
            )

    def check_capacity_for_lpn(self, lpn):
        """Raise UserError if loading this LPN would exceed vehicle capacity."""
        self.ensure_one()
        if self.max_load_weight and self.current_load_weight + lpn.gross_weight > self.max_load_weight:
            raise UserError(
                f'Loading {lpn.name} ({lpn.gross_weight:.1f} kg) would exceed vehicle '
                f'{self.display_name} weight limit ({self.max_load_weight:.1f} kg). '
                f'Current load: {self.current_load_weight:.1f} kg.'
            )
        if self.max_load_volume and self.current_load_volume + lpn.volume > self.max_load_volume:
            raise UserError(
                f'Loading {lpn.name} ({lpn.volume:.4f} m³) would exceed vehicle '
                f'{self.display_name} volume limit ({self.max_load_volume:.4f} m³). '
                f'Current volume: {self.current_load_volume:.4f} m³.'
            )

    def action_view_lpns(self):
        """Open LPN list filtered to LPNs on this vehicle."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': f'LPNs on {self.display_name}',
            'res_model': 'stock.package',
            'view_mode': 'list,form',
            'domain': [
                ('is_lpn', '=', True),
                ('fleet_vehicle_id', '=', self.id),
                ('lpn_state', '=', 'on_truck'),
            ],
            'context': {'default_is_lpn': True},
        }

