# Simplify Access Management - User Guide

**Version:** 19.0
**Author:** Pro Comrades
**Website:** www.procomrades.com
**Support:** info@procomrades.com | WhatsApp: +965 9604 5454

---

## Table of Contents

1. [Introduction](#introduction)
2. [Quick Start Guide](#quick-start-guide)
3. [Accounting Module Examples](#accounting-module-examples)
4. [Sales Module Examples](#sales-module-examples)
5. [Inventory Module Examples](#inventory-module-examples)
6. [Point of Sale Module Examples](#point-of-sale-module-examples)
7. [Purchase Module Examples](#purchase-module-examples)
8. [Global Access Features](#global-access-features)
9. [Domain Filter Reference](#domain-filter-reference)

---

## Introduction

Simplify Access Management is a comprehensive Odoo module that allows you to control access to fields, models, menus, views, and more across all Odoo modules without writing any code.

### Key Features

- **Model/App Access:** Control Reports, Actions, Views, Readonly, Create, Write, Delete, Export, Archive
- **Field Access:** Make fields Invisible or Readonly for any model/app
- **Menu Access:** Hide any menu or submenu for selected users
- **View Access:** Hide Tree, Form, Kanban, Calendar, Pivot & Graph views
- **Hide Tabs & Buttons:** Control visibility of tabs, smart buttons, and action buttons
- **Readonly Users:** Make any user completely readonly
- **Hide Chatter:** Option to hide chatter on forms
- **Hide Filters & Groups:** Control search filters and group by options
- **User-wise Management:** Create access rules per user or group
- **Multi-Company:** Full multi-company support

---

## Quick Start Guide

### Step 1: Create Access Management Record
Go to **Simplify Access Management** app and click **New**

### Step 2: Add Users
Select the users who will be affected by these access rules

### Step 3: Configure Access Rules
Use the tabs to configure:
- Hide Menu
- Model Access
- Field Access
- Button/Tab Access

### Step 4: Save and Test
Save the record and login as the affected user to verify the rules

---

## Accounting Module Examples

### Example 1: Hide Sale Journals from Dashboard

**Scenario:** You want Accounts Receivable staff to only see relevant journals, not sales journals.

**Steps:**
1. Create new Access Management record named "Account Receivable"
2. Add the Accounts Receivable users
3. Go to **Model Access** tab
4. Click **Add a line**
5. Select Model: `account.journal`
6. Enable **Apply Filter**
7. Set Filter: `[("type", "!=", "sale")]`
8. Save

**Result:** Users will not see Customer Invoices journal on the dashboard.

---

### Example 2: Hide Cost Fields from Sales Team

**Scenario:** Sales team should not see cost price or margin on invoices.

**Steps:**
1. Go to **Field Access** tab
2. Click **Add a line**
3. Select Model: `account.move.line`
4. Select Fields: `purchase_price`, `margin`, `margin_percent`
5. Enable **Invisible**
6. Save

---

### Example 3: Restrict Invoice Deletion

**Scenario:** Only managers can delete posted invoices.

**Steps:**
1. Go to **Model Access** tab
2. Add Model: `account.move`
3. Uncheck **Delete** option
4. Optionally enable **Apply Filter** with: `[("state", "=", "posted")]`

---

### Example 4: Hide Bank Reconciliation Menu

**Scenario:** Junior accountants should not access bank reconciliation.

**Steps:**
1. Go to **Hide Menu** tab
2. Click **Add a line**
3. Search and select: `Accounting > Bank Reconciliation`
4. Save

---

## Sales Module Examples

### Example 1: Hide Discount Field

**Scenario:** Only sales managers can give discounts on quotations.

**Steps:**
1. Go to **Field Access** tab
2. Select Model: `sale.order.line`
3. Select Field: `discount`
4. Enable **Invisible** or **Readonly**

---

### Example 2: Make Unit Price Readonly

**Scenario:** Salespeople cannot modify product prices.

**Steps:**
1. Go to **Field Access** tab
2. Select Model: `sale.order.line`
3. Select Field: `price_unit`
4. Enable **Readonly**

---

### Example 3: Hide Margin Information

**Scenario:** Hide profit margin from sales team.

**Steps:**
1. Go to **Field Access** tab
2. Select Model: `sale.order`
3. Select Fields: `margin`, `margin_percent`
4. Enable **Invisible**

---

### Example 4: Restrict Access to Only Own Quotations

**Scenario:** Salespeople can only see their own quotations.

**Steps:**
1. Go to **Model Access** tab
2. Select Model: `sale.order`
3. Enable **Apply Filter**
4. Set Filter: `[("user_id", "=", 0)]` (0 = current user)

> **Tip:** Using `0` in domain with user fields automatically converts to current logged-in user ID.

---

### Example 5: Hide "Confirm" Button Until Manager Approval

**Scenario:** Junior salespeople cannot confirm quotations directly.

**Steps:**
1. Go to **Button/Tab Access** tab
2. Select Model: `sale.order`
3. Click **Load View Nodes**
4. Find and select the **Confirm** button
5. Enable **Invisible**

---

## Inventory Module Examples

### Example 1: Hide Product Cost Price

**Scenario:** Warehouse staff should not see product costs.

**Steps:**
1. Go to **Field Access** tab
2. Select Model: `product.product`
3. Select Fields: `standard_price`, `cost_currency_id`
4. Enable **Invisible**

---

### Example 2: Restrict Stock Valuation Menu

**Scenario:** Only inventory managers can access stock valuation reports.

**Steps:**
1. Go to **Hide Menu** tab
2. Select: `Inventory > Reporting > Inventory Valuation`

---

### Example 3: Restrict Inventory Adjustments

**Scenario:** Only supervisors can perform inventory adjustments.

**Steps:**
1. Go to **Model Access** tab
2. Select Model: `stock.quant`
3. Uncheck **Create** and **Write**

---

### Example 4: Hide Specific Warehouse from Users

**Scenario:** Users can only see transfers from their assigned warehouse.

**Steps:**
1. Go to **Model Access** tab
2. Select Model: `stock.picking`
3. Enable **Apply Filter**
4. Set Filter: `[("picking_type_id.warehouse_id", "=", 1)]` (replace 1 with warehouse ID)

---

### Example 5: Hide "Validate" Button for Draft Transfers

**Scenario:** Prevent unauthorized validation of transfers.

**Steps:**
1. Go to **Button/Tab Access** tab
2. Select Model: `stock.picking`
3. Load View Nodes and find **Validate** button
4. Enable **Invisible**

---

## Point of Sale Module Examples

### Example 1: Hide POS Configuration Menu

**Scenario:** Cashiers should not access POS configuration.

**Steps:**
1. Go to **Hide Menu** tab
2. Select: `Point of Sale > Configuration`

---

### Example 2: Restrict Session Closing

**Scenario:** Only supervisors can close POS sessions.

**Steps:**
1. Go to **Button/Tab Access** tab
2. Select Model: `pos.session`
3. Load View Nodes and find **Close** button
4. Enable **Invisible**

---

### Example 3: Limit Access to Specific POS Sessions

**Scenario:** Cashiers can only see their own sessions.

**Steps:**
1. Go to **Model Access** tab
2. Select Model: `pos.session`
3. Enable **Apply Filter**
4. Set Filter: `[("user_id", "=", 0)]`

---

### Example 4: Hide POS Order History

**Scenario:** Cashiers should not access historical orders.

**Steps:**
1. Go to **Hide Menu** tab
2. Select: `Point of Sale > Orders`

---

### Example 5: Restrict Payment Method Visibility

**Scenario:** Limit which payment methods users can see.

**Steps:**
1. Go to **Model Access** tab
2. Select Model: `pos.payment.method`
3. Enable **Apply Filter**
4. Set Filter: `[("id", "in", [1, 2, 3])]` (specify allowed payment method IDs)

---

## Purchase Module Examples

### Example 1: Hide Vendor Prices from Non-Purchasers

**Scenario:** Only purchasing team can see vendor prices.

**Steps:**
1. Go to **Field Access** tab
2. Select Model: `product.supplierinfo`
3. Select Fields: `price`, `min_qty`
4. Enable **Invisible**

---

### Example 2: Restrict PO Confirmation

**Scenario:** Only purchase managers can confirm purchase orders.

**Steps:**
1. Go to **Button/Tab Access** tab
2. Select Model: `purchase.order`
3. Load View Nodes and find **Confirm Order** button
4. Enable **Invisible**

---

### Example 3: Limit PO Amount Visibility

**Scenario:** Users can only see POs under a certain amount.

**Steps:**
1. Go to **Model Access** tab
2. Select Model: `purchase.order`
3. Enable **Apply Filter**
4. Set Filter: `[("amount_total", "<=", 10000)]`

---

### Example 4: Hide Vendor Bills Menu

**Scenario:** Purchase team should not access vendor bills directly.

**Steps:**
1. Go to **Hide Menu** tab
2. Select: `Purchase > Vendor Bills`

---

### Example 5: Restrict Access to Own POs Only

**Scenario:** Buyers can only see their own purchase orders.

**Steps:**
1. Go to **Model Access** tab
2. Select Model: `purchase.order`
3. Enable **Apply Filter**
4. Set Filter: `[("user_id", "=", 0)]`

---

## Global Access Features

| Feature | Description |
|---------|-------------|
| **Make User Read-Only** | Enable **Read-Only** checkbox to make selected users completely read-only across all modules |
| **Disable Developer Mode** | Enable **Disable Developer Mode** to prevent users from accessing technical settings |
| **Hide Export** | Enable **Hide Export** to remove export functionality from all models |
| **Hide Import** | Enable **Hide Import** to remove import functionality from all models |
| **Hide Chatter** | Enable **Hide Chatter** to remove the chatter/activity section from all forms |
| **Disable Login** | Enable **Disable Login** to completely block user login |

---

## Domain Filter Reference

### Common Domain Operators

| Operator | Description | Example |
|----------|-------------|---------|
| `=` | Equals | `[("state", "=", "draft")]` |
| `!=` | Not equals | `[("type", "!=", "sale")]` |
| `in` | In list | `[("state", "in", ["draft", "sent"])]` |
| `not in` | Not in list | `[("state", "not in", ["cancel"])]` |
| `<`, `>` | Less/Greater than | `[("amount_total", ">", 1000)]` |
| `<=`, `>=` | Less/Greater or equal | `[("amount_total", ">=", 500)]` |
| `ilike` | Contains (case insensitive) | `[("name", "ilike", "sale")]` |
| `like` | Contains (case sensitive) | `[("name", "like", "Sale")]` |

### Special Values

- **`0` in user fields** = Current logged-in user
- **`0` in company fields** = Current company
- Use **`date_filter`** operator for dynamic date filters like "today", "this_week", "this_month"

### Date Filter Values

| Value | Description |
|-------|-------------|
| `today` | Records from today only |
| `this_week` | Records from current week |
| `this_month` | Records from current month |
| `this_quarter` | Records from current quarter |
| `this_year` | Records from current year |
| `last_day` | Records from yesterday |
| `last_week` | Records from previous week |
| `last_month` | Records from previous month |
| `last_quarter` | Records from previous quarter |
| `last_year` | Records from previous year |
| `last_7_days` | Records from last 7 days |
| `last_30_days` | Records from last 30 days |
| `last_90_days` | Records from last 90 days |
| `last_365_days` | Records from last 365 days |

---

## Support

**Email:** info@procomrades.com
**WhatsApp:** +965 9604 5454
**Website:** www.procomrades.com

---

*© 2024 Pro Comrades. All rights reserved.*
