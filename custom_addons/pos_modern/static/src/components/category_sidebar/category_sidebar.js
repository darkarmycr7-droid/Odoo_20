import { CategorySelector } from "@point_of_sale/app/components/category_selector/category_selector";

/**
 * Vertical category navigation for wide screens.
 *
 * Reuses the core CategorySelector logic (tree expansion, "has products"
 * filtering, images) and only changes the presentation.
 */
export class ModernCategorySidebar extends CategorySelector {
    static template = "pos_modern.CategorySidebar";

    getChildCategoriesInfo(category) {
        return {
            ...super.getChildCategoriesInfo(category),
            depth: category.allParents?.length || 0,
            hasChildren: Boolean(category.children?.length),
            initial: (category.name || "?").trim().charAt(0).toUpperCase(),
        };
    }

    get isAllSelected() {
        return !this.pos.selectedCategory?.id && !this.pos.modernFilter;
    }

    selectAll() {
        this.pos.modernFilter = null;
        this.pos.selectedCategory = null;
    }

    showCategoryImg(category) {
        return this.pos.config.show_category_images && category.imgSrc;
    }
}
