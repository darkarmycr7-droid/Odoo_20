import { patch } from "@web/core/utils/patch";
import { Navbar } from "@point_of_sale/app/components/navbar/navbar";
import { ModernClock } from "./modern_clock";

Navbar.components = { ...Navbar.components, ModernClock };

patch(Navbar.prototype, {
    get modernCompanyLogo() {
        return `/web/binary/company_logo?company=${this.pos.company.id}`;
    },
    get modernIsOnline() {
        return !this.pos.data.network.offline;
    },
    onModernLogoError(ev) {
        ev.target.classList.add("d-none");
    },
});
