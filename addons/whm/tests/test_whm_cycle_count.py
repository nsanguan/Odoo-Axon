# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Tests for WHM Cycle Count model."""
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'whm')
class TestWhmCycleCount(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # Use first available warehouse's internal location
        cls.warehouse = cls.env['stock.warehouse'].search([], limit=1)
        cls.stock_location = cls.env['stock.location'].create({
            'name': 'WHM Test Rack CC',
            'usage': 'internal',
            'location_id': cls.warehouse.lot_stock_id.location_id.id,
        })

        cls.product_a = cls.env['product.product'].create({
            'name': 'CC Test Product A',
            'type': 'consu',
            'is_storable': True,
        })
        cls.product_b = cls.env['product.product'].create({
            'name': 'CC Test Product B',
            'type': 'consu',
            'is_storable': True,
        })

        # Seed stock at location via the reliable API
        Quant = cls.env['stock.quant'].sudo()
        Quant._update_available_quantity(cls.product_a, cls.stock_location, 50.0)
        Quant._update_available_quantity(cls.product_b, cls.stock_location, 30.0)

    def _make_cycle_count(self):
        return self.env['whm.cycle.count'].create({
            'location_id': self.stock_location.id,
        })

    def test_cycle_count_name_sequence(self):
        """Cycle count should auto-assign a CC/ reference."""
        cc = self._make_cycle_count()
        self.assertTrue(cc.name.startswith('CC/'), f'Expected CC/ prefix, got: {cc.name}')

    def test_cycle_count_default_state(self):
        """New cycle count should be in draft state."""
        cc = self._make_cycle_count()
        self.assertEqual(cc.state, 'draft')

    def test_action_start_creates_lines(self):
        """Starting a cycle count should generate one line per quant."""
        cc = self._make_cycle_count()
        cc.action_start()
        self.assertEqual(cc.state, 'in_progress')
        self.assertGreaterEqual(len(cc.line_ids), 2, 'Should have at least 2 lines (product A + B)')

    def test_action_start_populates_expected_qty(self):
        """Lines should reflect system quantity at start."""
        cc = self._make_cycle_count()
        cc.action_start()
        for line in cc.line_ids:
            if line.product_id == self.product_a:
                self.assertAlmostEqual(line.expected_qty, 50.0)
            elif line.product_id == self.product_b:
                self.assertAlmostEqual(line.expected_qty, 30.0)

    def test_no_start_twice(self):
        """Starting an in-progress cycle count should raise."""
        from odoo.exceptions import UserError
        cc = self._make_cycle_count()
        cc.action_start()
        with self.assertRaises(UserError):
            cc.action_start()

    def test_cancel_draft(self):
        """Can cancel a draft cycle count."""
        cc = self._make_cycle_count()
        cc.action_cancel()
        self.assertEqual(cc.state, 'cancelled')

    def test_cancel_in_progress(self):
        """Can cancel an in-progress cycle count."""
        cc = self._make_cycle_count()
        cc.action_start()
        cc.action_cancel()
        self.assertEqual(cc.state, 'cancelled')

    def test_reset_to_draft(self):
        """Cancelled cycle count can be reset to draft; lines should be cleared."""
        cc = self._make_cycle_count()
        cc.action_start()
        line_count_before = len(cc.line_ids)
        self.assertGreater(line_count_before, 0)
        cc.action_cancel()
        cc.action_reset_to_draft()
        self.assertEqual(cc.state, 'draft')
        self.assertEqual(len(cc.line_ids), 0, 'Lines should be removed on reset')

    def test_discrepancy_count(self):
        """Discrepancy count should reflect lines with counted != expected."""
        cc = self._make_cycle_count()
        cc.action_start()
        # Simulate an operator changing one line
        line = cc.line_ids.filtered(lambda l: l.product_id == self.product_a)[:1]
        line.counted_qty = 45.0  # 5 units short
        self.assertEqual(cc.discrepancy_count, 1)

    def test_validate_adjusts_inventory(self):
        """Validate should update stock.quant quantities for discrepant lines."""
        cc = self._make_cycle_count()
        cc.action_start()

        line_a = cc.line_ids.filtered(lambda l: l.product_id == self.product_a)[:1]
        line_a.counted_qty = 42.0  # adjust down

        cc.action_validate()
        self.assertEqual(cc.state, 'done')

        # Confirm stock.quant reflects new qty
        quant = self.env['stock.quant'].search([
            ('location_id', '=', self.stock_location.id),
            ('product_id', '=', self.product_a.id),
        ], limit=1)
        self.assertAlmostEqual(quant.quantity, 42.0, places=2, msg='Stock should be adjusted to 42')

    def test_cannot_cancel_done(self):
        """Completed cycle counts cannot be cancelled."""
        from odoo.exceptions import UserError
        cc = self._make_cycle_count()
        cc.action_start()
        cc.action_validate()
        self.assertEqual(cc.state, 'done')
        with self.assertRaises(UserError):
            cc.action_cancel()

    def test_line_count(self):
        """line_count computed field should equal number of lines."""
        cc = self._make_cycle_count()
        cc.action_start()
        self.assertEqual(cc.line_count, len(cc.line_ids))

    def test_refresh_lines_in_progress(self):
        """action_refresh_lines updates expected qtys for in-progress count."""
        cc = self._make_cycle_count()
        cc.action_start()
        self.assertEqual(cc.state, 'in_progress')
        # Should not raise
        cc.action_refresh_lines()
        self.assertEqual(cc.state, 'in_progress')

    def test_refresh_lines_not_allowed_on_draft(self):
        """action_refresh_lines raises if cycle count is in draft state."""
        from odoo.exceptions import UserError
        cc = self._make_cycle_count()
        self.assertEqual(cc.state, 'draft')
        with self.assertRaises(UserError):
            cc.action_refresh_lines()

    def test_cycle_count_has_chatter(self):
        """Cycle count model inherits mail.thread (has message_ids field)."""
        cc = self._make_cycle_count()
        self.assertTrue(hasattr(cc, 'message_ids'))
        self.assertTrue(hasattr(cc, 'activity_ids'))
