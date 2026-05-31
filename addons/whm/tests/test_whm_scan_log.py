# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Tests for WHM Scan Log model and API."""
from odoo.tests import TransactionCase, tagged


@tagged('whm', 'whm_scan_log')
class TestWhmScanLog(TransactionCase):

    def test_log_scan_not_found(self):
        """log_scan creates entry with not_found result."""
        log = self.env['whm.scan.log'].log_scan('UNKNOWN-BAR-123', result='not_found')
        self.assertEqual(log.barcode, 'UNKNOWN-BAR-123')
        self.assertEqual(log.scan_result, 'not_found')
        self.assertFalse(log.lpn_id)

    def test_log_scan_with_lpn(self):
        """log_scan creates entry linked to an LPN."""
        lpn = self.env['stock.package'].create({
            'name': 'WHM-SCAN-001',
            'is_lpn': True,
            'lpn_state': 'active',
        })
        log = self.env['whm.scan.log'].log_scan(
            'WHM-SCAN-001', lpn_id=lpn.id, result='rack_suggested'
        )
        self.assertEqual(log.lpn_id, lpn)
        self.assertEqual(log.scan_result, 'rack_suggested')

    def test_log_scan_user_set(self):
        """log_scan automatically sets the current user."""
        log = self.env['whm.scan.log'].log_scan('TEST-BAR', result='not_found')
        self.assertEqual(log.user_id, self.env.user)

    def test_log_scan_has_date(self):
        """log_scan populates scan_date automatically."""
        log = self.env['whm.scan.log'].log_scan('DATE-TEST', result='not_found')
        self.assertTrue(log.scan_date)

    def test_cron_prune_old_scans(self):
        """Cron prunes scan logs older than 90 days."""
        from odoo import fields
        import datetime
        # Create a very old log directly (bypass default)
        old_log = self.env['whm.scan.log'].create({
            'barcode': 'OLD-SCAN',
            'scan_result': 'not_found',
            'scan_date': fields.Datetime.now() - datetime.timedelta(days=100),
        })
        # Create a recent log
        recent_log = self.env['whm.scan.log'].log_scan('RECENT-SCAN', result='not_found')
        self.env['whm.scan.log']._cron_prune_old_scans()
        # Old log should be deleted
        self.assertFalse(old_log.exists())
        # Recent log should remain
        self.assertTrue(recent_log.exists())

    def test_scan_log_search_by_barcode(self):
        """Can search scan logs by barcode."""
        self.env['whm.scan.log'].log_scan('SEARCH-001', result='not_found')
        logs = self.env['whm.scan.log'].search([('barcode', '=', 'SEARCH-001')])
        self.assertTrue(logs)

    def test_scan_log_all_result_types(self):
        """All result types can be stored."""
        for result in ('lpn_found', 'rack_suggested', 'pod_dispatched', 'not_found', 'error'):
            log = self.env['whm.scan.log'].log_scan(f'BAR-{result}', result=result)
            self.assertEqual(log.scan_result, result)
