/** @odoo-module **/
/**
 * WHM Smart Barcode Handler — Systray OWL Component
 *
 * Listens for barcode scans via Odoo's barcodeService bus (Odoo 19).
 * On scan: looks up the LPN, fetches auto-rack suggestions, shows a dialog.
 *
 * Key reference (confirmed from Odoo 19 source):
 *   addons/barcodes/static/src/barcode_handler_field.js
 *   → useBus(barcode.bus, "barcode_scanned", handler)
 */

import { Component, useState } from "@odoo/owl";
import { useBus, useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";

class WhmSmartBarcodeHandler extends Component {
    static template = "whm.WhmSmartBarcodeHandler";
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.dialog = useService("dialog");
        this.action = useService("action");
        this.barcode = useService("barcode");

        this.state = useState({
            scanning: false,
            lastLpn: null,
            suggestions: [],
        });

        // Odoo 19: listen on barcode.bus — confirmed from barcode_handler_field.js
        useBus(this.barcode.bus, "barcode_scanned", this._onBarcodeScanned.bind(this));
    }

    async _onBarcodeScanned(ev) {
        const barcode = ev.detail?.barcode;
        if (!barcode) return;

        this.state.scanning = true;
        try {
            // Look up the LPN by barcode (name or origin_ref)
            const lpns = await this.orm.searchRead(
                "stock.package",
                [
                    ["is_lpn", "=", true],
                    "|",
                    ["name", "=", barcode],
                    ["origin_ref", "=", barcode],
                ],
                ["id", "name", "lpn_state", "location_id", "batch_id"],
                { limit: 1 }
            );

            if (!lpns.length) {
                // Not a WHM LPN — allow other handlers to process normally
                return;
            }

            const lpn = lpns[0];
            this.state.lastLpn = lpn;

            // On-truck LPN: open POD confirmation wizard instead of rack dialog
            if (lpn.lpn_state === "on_truck") {
                await this.action.doAction({
                    type: "ir.actions.act_window",
                    name: `Confirm Delivery — ${lpn.name}`,
                    res_model: "whm.pod.wizard",
                    views: [[false, "form"]],
                    target: "new",
                    context: {
                        default_lpn_id: lpn.id,
                        default_batch_id: lpn.batch_id ? lpn.batch_id[0] : false,
                    },
                });
                return;
            }

            // Fetch auto-rack suggestions from the WHM algorithm
            const suggestions = await this.orm.call(
                "stock.location",
                "whm_get_rack_suggestion",
                [[], lpn.id]
            );
            this.state.suggestions = suggestions;

            this._showRackDialog(lpn, suggestions);
        } catch (err) {
            this.notification.add(
                `WHM Barcode error: ${err.message || err}`,
                { type: "danger" }
            );
        } finally {
            this.state.scanning = false;
        }
    }

    _showRackDialog(lpn, suggestions) {
        const self = this;
        this.dialog.add(WhmRackSuggestionDialog, {
            lpn,
            suggestions,
            onConfirm: async (locationId) => {
                await self.orm.call(
                    "stock.package",
                    "action_move_lpn_to_location",
                    [[lpn.id], locationId]
                );
                self.notification.add(
                    `LPN ${lpn.name} moved successfully.`,
                    { type: "success" }
                );
            },
        });
    }
}


class WhmRackSuggestionDialog extends Component {
    static template = "whm.WhmRackSuggestionDialog";
    static props = {
        lpn: Object,
        suggestions: Array,
        onConfirm: Function,
        close: Function,
    };

    setup() {
        this.state = useState({ selectedLocationId: null });
        if (this.props.suggestions.length) {
            this.state.selectedLocationId = this.props.suggestions[0].location_id;
        }
    }

    selectLocation(locationId) {
        this.state.selectedLocationId = locationId;
    }

    async confirm() {
        if (!this.state.selectedLocationId) return;
        await this.props.onConfirm(this.state.selectedLocationId);
        this.props.close();
    }

    cancel() {
        this.props.close();
    }
}


// Register the systray component so it mounts automatically in the top bar
registry.category("systray").add("whm.smart_barcode", {
    Component: WhmSmartBarcodeHandler,
    sequence: 1,
});
