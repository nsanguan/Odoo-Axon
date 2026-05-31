# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Test LPN lifecycle: create, activate, move, unpack, ship."""
from odoo.tests import tagged, Form
from odoo.tests.common import TransactionCase
from odoo.exceptions import UserError


@tagged('post_install', '-at_install', 'whm')
class TestWhmLpn(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Use first available warehouse
        cls.warehouse = cls.env['stock.warehouse'].search([], limit=1)
        cls.stock_location = cls.warehouse.lot_stock_id

        # Product for testing
        cls.product = cls.env['product.product'].create({
            'name': 'WHM Test Product',
            'type': 'consu',
            'is_storable': True,
            'uom_id': cls.env.ref('uom.product_uom_unit').id,
        })

    def _make_lpn(self, name=False, state='draft'):
        vals = {'is_lpn': True, 'lpn_state': state, 'location_id': self.stock_location.id}
        if name:
            vals['name'] = name
        return self.env['stock.package'].create(vals)

    def _add_quant(self, lpn, qty=10.0):
        self.env['stock.quant'].sudo()._update_available_quantity(
            product_id=self.product,
            location_id=self.stock_location,
            quantity=qty,
            package_id=lpn,
        )

    # ── Creation ──────────────────────────────────────────────────────────────

    def test_create_lpn_auto_sequence(self):
        """Auto-generated LPN names start with LPN/."""
        lpn = self._make_lpn()
        self.assertTrue(lpn.name.startswith('LPN/'), f'Expected LPN/ prefix, got {lpn.name}')
        self.assertEqual(lpn.lpn_state, 'draft')

    def test_create_lpn_explicit_name(self):
        lpn = self._make_lpn(name='TEST-LPN-001')
        self.assertEqual(lpn.name, 'TEST-LPN-001')

    # ── Activate ──────────────────────────────────────────────────────────────

    def test_activate_lpn(self):
        lpn = self._make_lpn()
        lpn.action_activate()
        self.assertEqual(lpn.lpn_state, 'active')

    # ── In Transit ────────────────────────────────────────────────────────────

    def test_set_in_transit(self):
        lpn = self._make_lpn(state='active')
        lpn.action_set_in_transit()
        self.assertEqual(lpn.lpn_state, 'in_transit')

    # ── Gross Weight Compute ──────────────────────────────────────────────────

    def test_gross_weight_compute(self):
        lpn = self._make_lpn(state='active')
        lpn.tare_weight = 2.0
        lpn.shipping_weight = 8.0
        lpn._compute_gross_weight()
        self.assertAlmostEqual(lpn.gross_weight, 10.0)

    # ── Full Unpack ───────────────────────────────────────────────────────────

    def test_full_unpack(self):
        lpn = self._make_lpn(state='active')
        self._add_quant(lpn, qty=5.0)
        self.assertTrue(lpn.contained_quant_ids)
        lpn.action_full_unpack()
        self.assertEqual(lpn.lpn_state, 'empty')
        # Contents should now be free (no package)
        free_quants = self.env['stock.quant'].search([
            ('product_id', '=', self.product.id),
            ('location_id', '=', self.stock_location.id),
            ('package_id', '=', False),
        ])
        self.assertTrue(any(q.quantity > 0 for q in free_quants))

    def test_unpack_shipped_raises(self):
        lpn = self._make_lpn(state='shipped')
        with self.assertRaises(UserError):
            lpn.action_full_unpack()

    # ── Move ─────────────────────────────────────────────────────────────────

    def test_move_lpn_to_location(self):
        lpn = self._make_lpn(state='active')
        self._add_quant(lpn, qty=3.0)
        # Create a second internal location
        dest = self.env['stock.location'].create({
            'name': 'WHM Test Rack A1',
            'usage': 'internal',
            'location_id': self.stock_location.location_id.id,
        })
        lpn.action_move_lpn_to_location(dest.id)
        self.assertEqual(lpn.contained_quant_ids[0].location_id.id, dest.id)

    def test_move_lpn_inactive_location_raises(self):
        lpn = self._make_lpn(state='active')
        with self.assertRaises(UserError):
            lpn.action_move_lpn_to_location(999999)

    # ── Merge ─────────────────────────────────────────────────────────────────

    def test_merge_lpns(self):
        lpn1 = self._make_lpn(state='active')
        lpn2 = self._make_lpn(state='active')
        self._add_quant(lpn1, qty=10.0)
        self._add_quant(lpn2, qty=5.0)

        wizard = self.env['whm.lpn.merge.wizard'].with_context(
            active_ids=[lpn1.id, lpn2.id]
        ).create({
            'source_lpn_ids': [(6, 0, [lpn1.id, lpn2.id])],
            'target_lpn_id': lpn1.id,
        })
        wizard.action_merge()

        # lpn1 should have all quants; lpn2 should be empty
        total_qty = sum(lpn1.contained_quant_ids.mapped('quantity'))
        self.assertAlmostEqual(total_qty, 15.0)
        self.assertEqual(lpn2.lpn_state, 'empty')

    def test_merge_different_locations_raises(self):
        lpn1 = self._make_lpn(state='active')
        dest = self.env['stock.location'].create({
            'name': 'WHM Test Rack B1',
            'usage': 'internal',
            'location_id': self.stock_location.location_id.id,
        })
        lpn2 = self.env['stock.package'].create({
            'is_lpn': True, 'lpn_state': 'active', 'location_id': dest.id,
        })
        wizard = self.env['whm.lpn.merge.wizard'].create({
            'source_lpn_ids': [(6, 0, [lpn1.id, lpn2.id])],
            'target_lpn_id': lpn1.id,
        })
        with self.assertRaises(UserError):
            wizard.action_merge()

    # ── Origin Ref Uniqueness ─────────────────────────────────────────────────

    def test_origin_ref_unique(self):
        """Two LPNs cannot share the same origin_ref."""
        # Use a ref that's unique per test run but verifiable
        import uuid
        ref = f'VENDOR-REF-{uuid.uuid4().hex.upper()}'
        # Clean up any stale records from prior crashed test runs
        self.env['stock.package'].search([('origin_ref', 'like', 'VENDOR-REF-%')]).unlink()
        self.env.cr.flush()
        self.env['stock.package'].create({'is_lpn': True, 'origin_ref': ref})
        self.env.cr.flush()
        with self.assertRaises(Exception):
            self.env['stock.package'].create({'is_lpn': True, 'origin_ref': ref})
            self.env.cr.flush()

    # ── Stale Detection ───────────────────────────────────────────────────────

    def test_days_in_state_computed(self):
        """days_in_state is computed, should be 0 for newly created LPN."""
        lpn = self.env['stock.package'].create({
            'name': 'WHM-STALE-001',
            'is_lpn': True,
            'lpn_state': 'active',
        })
        # Newly created with no last_state_change — days should be 0
        self.assertIn(lpn.days_in_state, (0, 1))  # allow 0 or 1 for tz edge

    def test_is_stale_false_for_new_lpn(self):
        """Newly activated LPN should not be stale."""
        lpn = self.env['stock.package'].create({
            'name': 'WHM-STALE-002',
            'is_lpn': True,
            'lpn_state': 'active',
        })
        # Just created, days_in_state = 0
        self.assertFalse(lpn.is_stale)

    def test_last_state_change_set_on_activate(self):
        """action_activate should set last_state_change."""
        lpn = self.env['stock.package'].create({
            'name': 'WHM-STATE-DATE-001',
            'is_lpn': True,
            'lpn_state': 'draft',
        })
        self.assertFalse(lpn.last_state_change)
        lpn.action_activate()
        self.assertTrue(lpn.last_state_change)

    # ── LPN Nesting ───────────────────────────────────────────────────────────

    def test_lpn_nesting_parent_child(self):
        """Child LPN can be assigned a parent LPN."""
        pallet = self.env['stock.package'].create({
            'name': 'WHM-PALLET-001',
            'is_lpn': True,
            'lpn_state': 'active',
        })
        carton = self.env['stock.package'].create({
            'name': 'WHM-CARTON-001',
            'is_lpn': True,
            'lpn_state': 'active',
            'parent_lpn_id': pallet.id,
        })
        self.assertEqual(carton.parent_lpn_id, pallet)
        self.assertIn(carton, pallet.child_lpn_ids)

    def test_lpn_child_count_computed(self):
        """child_lpn_count reflects number of nested LPNs."""
        pallet = self.env['stock.package'].create({
            'name': 'WHM-PALLET-002',
            'is_lpn': True,
            'lpn_state': 'active',
        })
        for i in range(3):
            self.env['stock.package'].create({
                'name': f'WHM-CARTON-{i:03d}-B',
                'is_lpn': True,
                'lpn_state': 'active',
                'parent_lpn_id': pallet.id,
            })
        self.assertEqual(pallet.child_lpn_count, 3)

    # ── Physical Dimension Constraints ────────────────────────────────────────

    def test_negative_tare_weight_rejected(self):
        """Negative tare weight should raise a validation error."""
        from odoo.exceptions import UserError
        lpn = self.env['stock.package'].create({
            'name': 'WHM-NEG-WEIGHT-001',
            'is_lpn': True,
            'lpn_state': 'active',
        })
        with self.assertRaises(UserError):
            lpn.tare_weight = -1.0
            lpn._check_physical_dims()
