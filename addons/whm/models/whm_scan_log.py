# Part of WHM. See LICENSE file for full copyright and licensing details.
"""WHM Scan Log — audit trail for all barcode scans processed by WHM."""
from odoo import api, fields, models


class WhmScanLog(models.Model):
    _name = 'whm.scan.log'
    _description = 'WHM Scan Log'
    _order = 'scan_date desc'
    _rec_name = 'barcode'

    scan_date = fields.Datetime(
        'Scanned At',
        default=fields.Datetime.now,
        readonly=True,
        index=True,
    )
    user_id = fields.Many2one(
        'res.users',
        string='Scanned By',
        default=lambda self: self.env.user,
        readonly=True,
        index=True,
    )
    barcode = fields.Char('Barcode', readonly=True)
    lpn_id = fields.Many2one('stock.package', string='Resolved LPN', readonly=True, index=True)
    scan_result = fields.Selection(
        selection=[
            ('lpn_found', 'LPN Found'),
            ('rack_suggested', 'Rack Suggested'),
            ('pod_dispatched', 'POD Dispatched'),
            ('not_found', 'Not Found'),
            ('error', 'Error'),
        ],
        string='Result',
        readonly=True,
        index=True,
    )
    location_id = fields.Many2one(
        'stock.location',
        string='Suggested Location',
        readonly=True,
    )
    note = fields.Char('Note', readonly=True)

    @api.model
    def log_scan(self, barcode, lpn_id=None, result='not_found', location_id=None, note=''):
        """Create a scan log entry. Called from OWL controller or RPC."""
        return self.create({
            'barcode': barcode,
            'lpn_id': lpn_id,
            'scan_result': result,
            'location_id': location_id,
            'note': note,
        })

    @api.model
    def _cron_prune_old_scans(self):
        """Keep only 90 days of scan history to prevent bloat."""
        cutoff = fields.Datetime.subtract(fields.Datetime.now(), days=90)
        old = self.search([('scan_date', '<', cutoff)])
        old.unlink()
