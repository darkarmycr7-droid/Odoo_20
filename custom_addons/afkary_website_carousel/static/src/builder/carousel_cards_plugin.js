import { Plugin } from "@html_editor/plugin";
import { registry } from "@web/core/registry";

/**
 * Website editor: clicking a card of an `afk_carousel` row shows Odoo's usual
 * toolbar (move, duplicate, remove) for the whole card.
 */
export class AfkCarouselCardsPlugin extends Plugin {
    static id = "afkCarouselCards";

    resources = {
        is_movable_selectors: { selector: ".afk_carousel > *", direction: "horizontal" },
    };
}

registry.category("website-plugins").add(AfkCarouselCardsPlugin.id, AfkCarouselCardsPlugin);
