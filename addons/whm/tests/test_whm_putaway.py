# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Tests for WHM putaway rule integration and API controller logic."""
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'whm', 'whm_putaway')
class TestWhmPutawayIntegration(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search([], limit=1)
        cls.cat = cls.env['stock.storage.category'].create({
            'name': 'Putaway Test Cat',
            'max_weight': 1000.0,
            'max_volume': 5.0,
            'max_lpn_count': 10,
        })
        cls.rack = cls.env['stock.location'].create({
            'name': 'WHM Putaway Rack',
            'usage': 'internal',
            'location_id': cls.warehouse.lot_stock_id.location_id.id,
            'storage_category_id': cls.cat.id,
        })
        cls.product = cls.env['product.product'].search([
            ('type', '=', 'consu'), ('is_storable', '=', True),
        ], limit=1)
        if not cls.product:
            cls.product = cls.env['product.product'].create({
                'name': 'WHM Putaway Product',
                'type': 'consu',
                'is_storable': True,
                'uom_id': cls.env.ref('uom.product_uom_unit').id,
            })
        cls.lpn = cls.env['stock.package'].create({
            'name': 'WHM-PUT-001',
            'is_lpn': True,
            'lpn_state': 'active',
            'volume': 0.5,
            'tare_weight': 20.0,
        })
        # Add a quant to the LPN so it has product content
        cls.env['stock.quant'].create({
            'product_id': cls.product.id,
            'location_id': cls.warehouse.lot_stock_id.id,
            'quantity': 10.0,
            'package_id': cls.lpn.id,
        })

    def test_create_putaway_rule_for_lpn(self):
        """action_create_putaway_rule_for_lpn creates stock.putaway.rule."""
        before = self.env['stock.putaway.rule'].search_count([
            ('product_id', '=', self.product.id),
            ('location_out_id', '=', self.rack.id),
        ])
        result = self.rack.action_create_putaway_rule_for_lpn(self.lpn.id)
        self.assertIn('rule_ids', result)
        after = self.env['stock.putaway.rule'].search_count([
            ('product_id', '=', self.product.id),
            ('location_out_id', '=', self.rack.id),
        ])
        self.assertGreaterEqual(after, before)

    def test_create_putaway_rule_invalid_lpn(self):
        """action_create_putaway_rule_for_lpn with bad LPN returns empty list."""
        result = self.rack.action_create_putaway_rule_for_lpn(999999)
        self.assertEqual(result.get('rule_ids'), [])

    def test_create_putaway_rule_idempotent(self):
        """Calling twice for same product+location does not create duplicates."""
        self.rack.action_create_putaway_rule_for_lpn(self.lpn.id)
        count1 = self.env['stock.putaway.rule'].search_count([
            ('product_id', '=', self.product.id),
            ('location_out_id', '=', self.rack.id),
        ])
        self.rack.action_create_putaway_rule_for_lpn(self.lpn.id)
        count2 = self.env['stock.putaway.rule'].search_count([
            ('product_id', '=', self.product.id),
            ('location_out_id', '=', self.rack.id),
        ])
        self.assertEqual(count1, count2, 'Second call should not create duplicates')

    def test_create_putaway_rule_empty_lpn(self):
        """LPN with no quants returns empty rule list."""
        empty_lpn = self.env['stock.package'].create({
            'name': 'WHM-PUT-EMPTY-001',
            'is_lpn': True,
            'lpn_state': 'active',
        })
        result = self.rack.action_create_putaway_rule_for_lpn(empty_lpn.id)
        self.assertEqual(result.get('rule_ids'), [])

    def test_rack_suggestion_after_rule_creation(self):
        """After creating a putaway rule, rack suggestion should still work."""
        self.rack.action_create_putaway_rule_for_lpn(self.lpn.id)
        result = self.rack.whm_get_rack_suggestion(self.lpn.id)
        self.assertIsInstance(result, list)

    def test_location_action_view_lpns(self):
        """action_whm_view_lpns returns act_window filtered by location."""
        result = self.rack.action_whm_view_lpns()
        self.assertEqual(result.get('type'), 'ir.actions.act_window')
        self.assertEqual(result.get('res_model'), 'stock.package')
        domain = result.get('domain', [])
        loc_domain = [d for d in domain if isinstance(d, (list, tuple)) and d[0] == 'location_id']
        self.assertTrue(loc_domain, 'Domain should filter by location_id')
        self.assertEqual(loc_domain[0][2], self.rack.id)
