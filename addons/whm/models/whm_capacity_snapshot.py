# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Hourly capacity snapshots for trending and capacity dashboards."""
from odoo import api, fields, models


class WhmCapacitySnapshot(models.Model):
    _name = 'whm.location.capacity.snapshot'
    _description = 'WHM Location Capacity Snapshot'
    _order = 'snapshot_date desc'

    location_id = fields.Many2one(
        'stock.location',
        required=True,
        ondelete='cascade',
        index=True,
    )
    snapshot_date = fields.Datetime(default=fields.Datetime.now, readonly=True)
    weight_pct = fields.Float(digits=(5, 1))
    volume_pct = fields.Float(digits=(5, 1))
    lpn_count = fields.Integer()
    lpn_pct = fields.Float(digits=(5, 1))
    capacity_status = fields.Selection([
        ('ok', 'OK'),
        ('warning', 'Warning'),
        ('critical', 'Critical'),
    ])

    @api.model
    def _cron_snapshot_capacity(self):
        """Hourly cron: snapshot capacity for all capacity-managed locations."""
        locations = self.env['stock.location'].search([
            ('usage', '=', 'internal'),
            ('storage_category_id', '!=', False),
            ('active', '=', True),
        ])
    @api.model
    def _cron_prune_old_snapshots(self):
        """Keep only 30 days of capacity snapshot history."""
        cutoff = fields.Datetime.subtract(fields.Datetime.now(), days=30)
        old = self.search([('snapshot_date', '<', cutoff)])
        old.unlink()
