[Navigation](../../NAVIGATION.md)

# Platform order management for administrators

## Purpose and authorization

The administration order inbox covers platform order requests, confirmed native order snapshots, customer contact/delivery details and each historical seller slice. It uses explicit admin operations; customer/seller owner-scoped APIs retain their original ownership rules.

Every read and refresh requires an active ADMIN account, commerce.manage_platform_orders and enabled private order history. Permission checks read the current account from the database. Migration commerce.0020 adds the Django permission without granting it to ordinary accounts. The builtin full-privilege administrator already satisfies it; other administrators must receive it explicitly through the existing permission-management process. This permission includes order contact/address visibility and should be assigned to staff handling those records.

Cancellation reviews independently require commerce.manage_order_cancellations and their original policy/state/revision/self-review guards. The shipment-operations link requires commerce.view_manual_shipments; actual shipment writes still require their existing dedicated permissions and confirmation. This module does not bypass those separate grants.

## API contract

All operations use the normal POST /graphql/ session/CSRF transport.

| Operation | Inputs | Behavior |
|---|---|---|
| adminPlatformOrders | first, beforeId, state, nativeStatus, search optional | Bounded local inbox, newest placement ID first |
| adminPlatformOrder | id: ID! | Authorized local order/request detail, contact/address snapshot and store slices |
| adminPlatformOrderSummary | None | Counts over all authorized platform records, independent of current filters/page |
| adminRefreshPlatformOrder | id: ID! | Read-only native order refresh or pending-outcome reconciliation; returns ok/order/errors |

first defaults to POLICY_ORDERS_PAGE_SIZE and must be in 1..that configured bound. beforeId is a positive signed-64-bit local placement ID. Page output is items/hasNextPage/endId. Search is bounded to 120 characters and matches displayed order number, customer username/name or entitled shop name; joins are deduplicated. state accepts PENDING (SUBMITTING/UNKNOWN), CREATED (CREATED/CREATED_REVIEW_REQUIRED), CREATED_REVIEW_REQUIRED or REJECTED. nativeStatus accepts the allowlisted native order statuses. Invalid values fail with field-specific validation errors.

Summary returns total, pending, reviewRequired, unconfirmed and canceled. List rows include local ID, nullable number/nativeStatus/isPaid, request state, paymentMethod, total, customer display/username, createdAt/observedAt and attentionReasons. For requests with no proven order, total is the expected checkout quote; it is not a payment observation. Detail adds clientReference, failureCode, nullable order, seller slices and auxiliary capability flags. The order projection includes real line money and contact/address fields but replaces native order IDs with the local placement ID. Native checkout IDs/tokens, app credentials and arbitrary upstream query input are not exposed.

Seller slices show the historical entitled seller, shop, cached own lines/count, preparation state, carrier/tracking and source/isDemo. Current store ownership is not substituted for the historical seller. A legacy demo record is labelled separately from MANUAL preparation; neither is native fulfillment or payment evidence.

## Refresh and unresolved requests

List/detail/summary queries do not call Saleor or create work records. Refresh for a created order reads only its server-bound native ID, verifies order/checkout/channel binding and refreshes the existing snapshot. For SUBMITTING/UNKNOWN, it searches the server-bound checkout token/channel and links only an existing proven order. No match leaves the original request pending. Provider errors retain the record and its reference.

Administrator identity/permission is rechecked after the native read before finalization. The refresh mutation never submits orderCreateFromCheckout, orderCancel, a payment or fulfillment mutation. It does not clear an unresolved intent, replace its UUID, create a fake order or edit the quoted amount. Historical seller proof enrichment retains its existing guards.

Cancellation execution remains a separate explicitly authorized workflow. Its seller-scope preflight now uses PROOF_FIELDS including product/variant identities, while the core order projection remains minimal. A review decision alone does not cancel/refund an order.

## Interface

Administration opens Orders by default. Counts link to the corresponding request/native-state filters. Search, state/status filters, Previous/Next pagination and manual refresh are available. Visible active inboxes check for updates about every 30 seconds/on focus; polling pauses while a detail modal is open or an action is busy.

Manage request opens items/prices, customer contact/address, observed charged amount, last native observation and seller preparation/tracking. Refresh / reconcile status preserves pending outcomes and reports them explicitly. Authorized operators can open the cancellation queue or shipment operations.

Cancellation queue now omits a hard-coded first=25 and follows its server-configured default (20 in the template). Seller-application queries also use their configured default. Shop/account/application/cancellation cursors are independent, with Previous/Next navigation; activating a tab reloads its current page. Cancellation requests can be reviewed with message, current revision and client reference using the existing API. No review click implicitly executes a native cancellation.

## Installation and checks

Preserve env, media and volumes, update the full source and run builtin-setup to apply commerce.0020 and rebuild server/frontend. No order reset or reseed deletion is required. API contracts are regenerated through export_contracts.py; nested Money/TaxedAmount leaves remain complete even at the general selection-depth boundary.

Tests cover role/permission denial before native reads, full-platform scope without changing owner APIs, local-only listing, filtering/pagination, pending reconciliation without duplicate create, unchanged unresolved records, admin revocation after native reads, actual generated GraphQL detail/refresh money and default cancellation pagination. UI checks cover the default order inbox, detail/contact display, search/cursors, read-only reconciliation and cancellation review. Controlled-provider/SQLite/jsdom tests do not replace live Docker/PostgreSQL/Saleor validation.

[Navigation](../../NAVIGATION.md)
