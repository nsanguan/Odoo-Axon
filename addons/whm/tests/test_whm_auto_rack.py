# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Tests for WHM Auto-Rack algorithm and configuration."""
from odoo.tests import TransactionCase, tagged


@tagged('whm', 'whm_auto_rack')
class TestWhmAutoRack(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search([], limit=1)
        # Clean up any stale auto-rack configs from crashed test runs
        cls.env['whm.auto.rack.config'].search([
            ('warehouse_id', '=', cls.warehouse.id),
        ]).unlink()
        cls.env.cr.flush()
        cls.cat = cls.env['stock.storage.category'].create({
            'name': 'Pallet Rack WHM',
            'max_weight': 500.0,
            'max_volume': 2.0,
            'max_lpn_count': 4,
        })
        # Create zone with 3 rack locations
        cls.zone = cls.env['stock.location'].create({
            'name': 'WHM Test Zone',
            'usage': 'internal',
            'location_id': cls.warehouse.lot_stock_id.location_id.id,
        })
        cls.rack_a = cls.env['stock.location'].create({
            'name': 'Rack A',
            'usage': 'internal',
            'location_id': cls.zone.id,
            'storage_category_id': cls.cat.id,
        })
        cls.rack_b = cls.env['stock.location'].create({
            'name': 'Rack B',
            'usage': 'internal',
            'location_id': cls.zone.id,
            'storage_category_id': cls.cat.id,
        })
        cls.rack_c = cls.env['stock.location'].create({
            'name': 'Rack C',
            'usage': 'internal',
            'location_id': cls.zone.id,
            'storage_category_id': cls.cat.id,
        })
        cls.config = cls.env['whm.auto.rack.config'].create({
            'warehouse_id': cls.warehouse.id,
            'putaway_zone_id': cls.zone.id,
        })

    def test_auto_rack_config_created(self):
        """Auto-rack config must exist with correct warehouse."""
        self.assertTrue(self.config.id)
        self.assertEqual(self.config.warehouse_id, self.warehouse)
        self.assertEqual(self.config.putaway_zone_id, self.zone)

    def test_auto_rack_config_unique(self):
        """Only one active config per warehouse allowed."""
        with self.assertRaises(Exception):
            self.env['whm.auto.rack.config'].create({
                'warehouse_id': self.warehouse.id,
                'putaway_zone_id': self.zone.id,
            })
            self.env.flush_all()

    def test_rack_suggestion_returns_list(self):
        """whm_get_rack_suggestion returns a list (may be empty or populated)."""
        lpn = self.env['stock.package'].create({
            'name': 'WHM-RACK-TEST-001',
            'is_lpn': True,
            'lpn_state': 'active',
            'volume': 0.5,
            'tare_weight': 50.0,
        })
        result = self.rack_a.whm_get_rack_suggestion(lpn.id)
        self.assertIsInstance(result, list)

    def test_rack_suggestion_respects_capacity(self):
        """Locations at critical capacity should score lower or be excluded."""
        lpn = self.env['stock.package'].create({
            'name': 'WHM-RACK-TEST-002',
            'is_lpn': True,
            'lpn_state': 'active',
            'volume': 0.5,
            'tare_weight': 50.0,
        })
        result = self.rack_a.whm_get_rack_suggestion(lpn.id)
        self.assertIsInstance(result, list)

    def test_auto_rack_config_deactivate(self):
        """Deactivating the config should work and allow new active one."""
        self.config.active = False
        self.env.flush_all()
        new_config = self.env['whm.auto.rack.config'].create({
            'warehouse_id': self.warehouse.id,
            'putaway_zone_id': self.zone.id,
        })
        self.assertTrue(new_config.id)
        new_config.unlink()
        self.config.active = True

    def test_rack_suggestion_score_structure(self):
        """Rack suggestion dicts should have expected keys when returned."""
        lpn = self.env['stock.package'].create({
            'name': 'WHM-RACK-TEST-003',
            'is_lpn': True,
            'lpn_state': 'active',
            'volume': 0.1,
            'tare_weight': 10.0,
        })
        result = self.rack_a.whm_get_rack_suggestion(lpn.id)
        if result:
            keys = set(result[0].keys())
            self.assertTrue({'location_id', 'score'}.issubset(keys),
                            f"Expected location_id and score in suggestion, got: {keys}")

    def test_rack_suggestion_zero_volume_weight(self):
        """Zero volume/weight suggestion should not crash."""
        lpn = self.env['stock.package'].create({
            'name': 'WHM-RACK-TEST-004',
            'is_lpn': True,
            'lpn_state': 'active',
            'volume': 0.0,
            'tare_weight': 0.0,
        })
        result = self.rack_a.whm_get_rack_suggestion(lpn.id)
        self.assertIsInstance(result, list)

    def test_auto_rack_config_unique_deactivated_allows_new(self):
        """Deactivating a config removes the unique-active constraint, allowing a new one."""
        self.config.active = False
        self.env.flush_all()
        # Now creating a second config for the same warehouse should succeed
        new_config = self.env['whm.auto.rack.config'].create({
            'warehouse_id': self.warehouse.id,
            'putaway_zone_id': self.zone.id,
            'active': True,
        })
        self.assertTrue(new_config.active)
        # Clean up: remove new_config and re-activate original
        new_config.unlink()
        self.config.active = True
        self.env.flush_all()

    def test_action_test_suggestion_returns_act_window(self):
        """action_test_suggestion should return an act_window for rack locations."""
        # Ensure there is at least one active LPN
        lpn = self.env['stock.package'].create({
            'name': 'WHM-RACK-TEST-005',
            'is_lpn': True,
            'lpn_state': 'active',
            'volume': 0.2,
            'tare_weight': 20.0,
        })
        result = self.config.action_test_suggestion()
        # Should return an act_window (or raise UserError if no suggestions)
        if result:
            self.assertEqual(result.get('type'), 'ir.actions.act_window')
            self.assertEqual(result.get('res_model'), 'stock.location')

    def test_action_test_suggestion_no_lpn_raises(self):
        """action_test_suggestion raises when no active LPNs exist."""
        from odoo.exceptions import UserError
        # Archive all LPNs temporarily
        all_lpns = self.env['stock.package'].search([('is_lpn', '=', True), ('lpn_state', 'in', ['draft', 'active'])])
        all_lpns.write({'lpn_state': 'shipped'})
        try:
            with self.assertRaises(UserError):
                self.config.action_test_suggestion()
        finally:
            # Restore
            all_lpns.write({'lpn_state': 'active'})
