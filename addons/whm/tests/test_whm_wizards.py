# Part of WHM. See LICENSE file for full copyright and licensing details.
"""Tests for WHM wizard operations: split, merge, move, and unpack."""
from odoo.tests import TransactionCase, tagged
from odoo.exceptions import UserError


@tagged('post_install', '-at_install', 'whm')
class TestWhmWizards(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search([], limit=1)
        cls.location = cls.warehouse.lot_stock_id
        cls.location2 = cls.env['stock.location'].create({
            'name': 'WHM Test Location B',
            'usage': 'internal',
            'location_id': cls.location.location_id.id,
        })

        cls.product = cls.env['product.product'].create({
            'name': 'Wizard Test Product',
            'type': 'consu',
            'is_storable': True,
        })
        cls.product2 = cls.env['product.product'].create({
            'name': 'Wizard Test Product 2',
            'type': 'consu',
            'is_storable': True,
        })

    def _make_lpn(self, qty=10.0, product=None, location=None, state='active'):
        product = product or self.product
        location = location or self.location
        lpn = self.env['stock.package'].create({
            'is_lpn': True,
            'lpn_state': state,
        })
        self.env['stock.quant'].sudo()._update_available_quantity(
            product, location, qty, package_id=lpn
        )
        return lpn

    # ── Move Wizard ───────────────────────────────────────────────────────────

    def test_move_wizard_relocates_quants(self):
        """Move wizard should relocate LPN quants to target location."""
        lpn = self._make_lpn(qty=15.0)
        wizard = self.env['whm.move.wizard'].with_context(default_lpn_id=lpn.id).create({
            'lpn_id': lpn.id,
            'destination_location_id': self.location2.id,
        })
        wizard.action_move()
        # All quants should now be at location2
        quant = self.env['stock.quant'].search([
            ('package_id', '=', lpn.id),
            ('location_id', '=', self.location2.id),
            ('quantity', '>', 0),
        ])
        self.assertTrue(quant, 'Quants should have moved to location2')

    def test_move_wizard_invalid_location_raises(self):
        """Move wizard should reject shipped LPNs (invalid state for move)."""
        lpn = self._make_lpn()
        lpn.write({'lpn_state': 'shipped'})
        with self.assertRaises(UserError):
            wizard = self.env['whm.move.wizard'].create({
                'lpn_id': lpn.id,
                'destination_location_id': self.location2.id,
            })
            wizard.action_move()

    # ── Split Wizard ──────────────────────────────────────────────────────────

    def test_split_wizard_creates_new_lpn(self):
        """Split wizard should produce a second LPN with partial qty."""
        lpn = self._make_lpn(qty=20.0)
        quant = lpn.contained_quant_ids[:1]

        wizard = self.env['whm.lpn.split.wizard'].with_context(
            default_lpn_id=lpn.id
        ).create({
            'lpn_id': lpn.id,
            'line_ids': [(0, 0, {
                'quant_id': quant.id,
                'split_qty': 8.0,
            })],
        })
        result_action = wizard.action_split()
        # Source LPN should have 12 remaining
        remaining = sum(lpn.contained_quant_ids.mapped('quantity'))
        self.assertAlmostEqual(remaining, 12.0)
        # A new LPN must exist (the action returns it)
        new_lpn_id = result_action.get('res_id')
        self.assertTrue(new_lpn_id, 'Split should return a new LPN id')

    def test_split_wizard_cannot_split_empty(self):
        """Splitting an empty LPN should raise via the LPN action."""
        lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'active'})
        with self.assertRaises(UserError):
            lpn.action_split_lpn()

    # ── Merge Wizard ──────────────────────────────────────────────────────────

    def test_merge_wizard_consolidates_quants(self):
        """Merge wizard should move all quants from source LPNs to target LPN."""
        lpn_a = self._make_lpn(qty=10.0)
        lpn_b = self._make_lpn(qty=15.0)

        wizard = self.env['whm.lpn.merge.wizard'].create({
            'source_lpn_ids': [(6, 0, [lpn_a.id, lpn_b.id])],
            'target_lpn_id': lpn_a.id,
        })
        wizard.action_merge()
        # Target should have all quants
        total = sum(lpn_a.contained_quant_ids.mapped('quantity'))
        self.assertAlmostEqual(total, 25.0)

    def test_merge_different_locations_raises(self):
        """Merging LPNs at different locations should raise."""
        lpn_a = self._make_lpn(qty=10.0, location=self.location)
        lpn_b = self._make_lpn(qty=5.0, location=self.location2)
        with self.assertRaises(UserError):
            lpn_a.action_merge_lpns() | lpn_b.action_merge_lpns()
            wizard = self.env['whm.lpn.merge.wizard'].create({
                'source_lpn_ids': [(6, 0, [lpn_a.id, lpn_b.id])],
                'target_lpn_id': lpn_a.id,
            })
            wizard.action_merge()

    # ── Unpack Wizard ─────────────────────────────────────────────────────────

    def test_full_unpack_removes_quants_from_lpn(self):
        """Full unpack should dissociate quants from LPN and set state=empty."""
        lpn = self._make_lpn(qty=10.0)
        lpn.action_full_unpack()
        self.assertEqual(lpn.lpn_state, 'empty')
        self.assertEqual(len(lpn.contained_quant_ids.filtered(lambda q: q.quantity > 0)), 0)

    def test_cannot_unpack_shipped_lpn(self):
        """Unpacking a shipped LPN should raise."""
        lpn = self._make_lpn(qty=10.0)
        lpn.write({'lpn_state': 'shipped'})
        with self.assertRaises(UserError):
            lpn.action_full_unpack()

    # ── Pack Wizard ───────────────────────────────────────────────────────────

    def _make_loose_quant(self, product=None, qty=20.0, location=None):
        """Create a loose quant (no package) at the given location."""
        product = product or self.product
        location = location or self.location
        quant = self.env['stock.quant'].sudo()._update_available_quantity(
            product, location, qty
        )
        # Return unpackaged quants at this location for this product
        return self.env['stock.quant'].search([
            ('product_id', '=', product.id),
            ('location_id', '=', location.id),
            ('package_id', '=', False),
            ('quantity', '>', 0),
        ], limit=1)

    def test_pack_wizard_packs_full_quant_into_lpn(self):
        """Packing a full quant should move it into the LPN."""
        loose = self._make_loose_quant(qty=15.0)
        lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'active'})
        wizard = self.env['whm.pack.wizard'].with_context(
            default_lpn_id=lpn.id
        ).create({
            'lpn_id': lpn.id,
            'source_location_id': self.location.id,
            'line_ids': [(0, 0, {
                'quant_id': loose.id,
                'pack_qty': 15.0,
                'selected': True,
            })],
        })
        wizard.action_pack()
        lpn_quants = lpn.contained_quant_ids.filtered(lambda q: q.quantity > 0)
        self.assertTrue(lpn_quants, 'Quant should now be inside the LPN')
        self.assertAlmostEqual(sum(lpn_quants.mapped('quantity')), 15.0)

    def test_pack_wizard_partial_qty(self):
        """Packing partial qty should leave remainder as loose stock."""
        loose = self._make_loose_quant(qty=20.0)
        original_qty = loose.quantity
        lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'active'})
        wizard = self.env['whm.pack.wizard'].create({
            'lpn_id': lpn.id,
            'source_location_id': self.location.id,
            'line_ids': [(0, 0, {
                'quant_id': loose.id,
                'pack_qty': 8.0,
                'selected': True,
            })],
        })
        wizard.action_pack()
        # Original quant should have 12 remaining
        self.assertAlmostEqual(loose.quantity, original_qty - 8.0)
        packed = lpn.contained_quant_ids.filtered(lambda q: q.quantity > 0)
        self.assertAlmostEqual(sum(packed.mapped('quantity')), 8.0)

    def test_pack_wizard_activates_draft_lpn(self):
        """Packing into a draft LPN should activate it."""
        loose = self._make_loose_quant(qty=5.0)
        lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'draft'})
        wizard = self.env['whm.pack.wizard'].create({
            'lpn_id': lpn.id,
            'source_location_id': self.location.id,
            'line_ids': [(0, 0, {
                'quant_id': loose.id,
                'pack_qty': 5.0,
                'selected': True,
            })],
        })
        wizard.action_pack()
        self.assertEqual(lpn.lpn_state, 'active')

    def test_pack_wizard_no_selection_raises(self):
        """Confirming with nothing selected should raise UserError."""
        loose = self._make_loose_quant(qty=10.0)
        lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'active'})
        wizard = self.env['whm.pack.wizard'].create({
            'lpn_id': lpn.id,
            'source_location_id': self.location.id,
            'line_ids': [(0, 0, {
                'quant_id': loose.id,
                'pack_qty': 10.0,
                'selected': False,  # not selected
            })],
        })
        with self.assertRaises(UserError):
            wizard.action_pack()

    def test_pack_wizard_shipped_lpn_raises(self):
        """Packing into a shipped LPN should raise UserError."""
        loose = self._make_loose_quant(qty=5.0)
        lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'shipped'})
        wizard = self.env['whm.pack.wizard'].create({
            'lpn_id': lpn.id,
            'source_location_id': self.location.id,
            'line_ids': [(0, 0, {
                'quant_id': loose.id,
                'pack_qty': 5.0,
                'selected': True,
            })],
        })
        with self.assertRaises(UserError):
            wizard.action_pack()

    def test_pack_wizard_excess_qty_raises(self):
        """Packing more than available should raise UserError."""
        loose = self._make_loose_quant(qty=5.0)
        lpn = self.env['stock.package'].create({'is_lpn': True, 'lpn_state': 'active'})
        wizard = self.env['whm.pack.wizard'].create({
            'lpn_id': lpn.id,
            'source_location_id': self.location.id,
            'line_ids': [(0, 0, {
                'quant_id': loose.id,
                'pack_qty': 999.0,  # way more than available
                'selected': True,
            })],
        })
        with self.assertRaises(UserError):
            wizard.action_pack()
