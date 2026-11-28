[Navigation](../NAVIGATION.md)

# Brand Library frontend

## Scope

This source tree contains the new public Fuzcake Universe Brand Library. It presents original namecards and full brand descriptions from the [read-only brand API](../documents/modules/FUZCAKE_BRANDS.md). It does not reuse the previous marketplace layout or import its users, products, transactions or seed fixtures.

The page is an independent module. Package metadata sets `fuzcake.marketplaceReady` to false. It is not registered with devctl and has no marketplace Docker entry point; enabling a new entry point must preserve the existing shopping workflows. See the current platform and module guides for supported routes.

## Public collection

`/shop`, `/products/<id>`, `/stores` and `/stores/<slug>` provide the new [public product/store module](../documents/frontend/PUBLIC_COLLECTION.md). Footer links make it discoverable from the existing modules. Optional device search history is separate from account/activity data.

`/bag` provides the [account-owned shopping bag](../documents/frontend/SHOPPING_BAG.md); product details support variant selection and Add to bag. Absolute quantities, displayed account scope and native timestamps prevent stale forms from silently overwriting another session's bag. Uncertain writes are checked by reads, never automatically repeated. This module does not place orders or take payments and does not make the entire marketplace ready for launcher selection.

`FUZCAKE_SALEOR_TARGET` selects the fixed Saleor origin for thumbnail reads. `FUZCAKE_MEDIA_TARGET` optionally selects a static gateway that exposes /saleor-media/; blank uses the Saleor origin and /media/ rewrite. Neither target may include credentials or paths, and media proxying removes browser cookies and Authorization. Production serving needs equivalent explicit routes.

## Run and build

Use the Node version in package.json and the committed npm lockfile:

```bash
cd frontend-fuzcake-v1
npm ci
npm run dev
npm test
npm run build
```

The development server listens on port 5175. FUZCAKE_API_TARGET is a server-side HTTP origin for the same-origin `/api/` proxy; it cannot include credentials, a path, query or fragment. The default is http://127.0.0.1:18471. Use an enabled fuzcake backend with the brand API available. This frontend never enables the profile, seeds data or changes application policy.

Do not point the page at a static fixture to hide backend errors. Loading, unavailable-profile, network failure, retry and no-match states explain what happened without exposing server text or internal status codes.

## Additional modules

`/wallet` provides the Fuzcake wallet module. `/policies` provides public versioned policy documents; `/register` and `/sign-in` provide Customer registration and account access. Read [LEGAL_POLICIES](../documents/modules/LEGAL_POLICIES.md) before upgrading an existing deployment: publication is required before new registrations, and older registration clients need the mandatory publication ID. Account security routes `/verify-email`, `/forgot-password`, `/reset-password` and `/account/security` use the [account access contract](../documents/modules/ACCOUNT_ACCESS.md). They do not start email or password writes on page load. The new routes do not change the package marketplace-readiness gate.

`BRAND_UI_SCREENSHOTS`, `POLICY_UI_SCREENSHOTS` and `WALLET_UI_SCREENSHOTS` select alternate screenshot directories for browser regressions, so historical visual evidence need not be overwritten. The wallet and policy browser runners must be invoked through their isolated Django test cases.

## Interactions and accessibility

Category buttons filter banking, wallets and delivery. Search matches names, specialties and descriptions without keeping browser storage or custom search history. Refresh preserves the current query, category and existing cards; disposed requests are aborted and cannot overwrite a later state.

About opens a styled native dialog with the full description, specialty and tagline. Mouse, touch, keyboard, Escape and backdrop dismissal work; focus remains in the dialog and returns to its trigger after closing. Background scrolling is locked while the dialog is open. The close animation completes before unmounting; reduced motion removes nonessential animation.

All eleven namecards use distinct local typefaces and official Lucide icons. About controls use the preserved official Google Material Symbols subset after it loads, with a Lucide fallback while loading or if unavailable. No text character or custom-drawn substitute stands in for an icon.

## Fonts, assets and licensing

[Font provenance](../fuzcake-data/assets/fonts/manifest.json) records source revisions, hashes and original OFL notices. Fonts are served locally; a normal page load does not call Google Fonts or an external font host. Public license copies are delivered with the build. The Material subset is preserved byte-for-byte with its [source manifest](../fuzcake-data/assets/icons/material-symbols/source.json); it is a third-party asset, not reused builtin sample data or layout.

Original reusable namecard PNGs and their manifest are in [fuzcake-data/assets/namecards](../fuzcake-data/assets/namecards/manifest.json). Their original compositions retain the collection's attribution license; upstream fonts and icons retain their notices. React application code uses AGPL-3.0-only.

## Browser checks and namecard exports

With the development server and real brand API running:

```bash
npm run test:browser
npm run export:namecards
```

The browser runner uses Chromium from PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH, `/usr/bin/chromium` when installed, or Playwright's installed browser. BRAND_UI_URL can select a different local test URL. Install a compatible browser with Playwright if neither is present. Error/loading cases are explicitly intercepted in the browser; normal reads use the real backend. Screenshots go into documents/references/brand-ui. Exports create eleven 1280 by 800 PNG compositions and record source hashes, browser version, font and icon attribution.

## Advanced Customer search

[Customer search](../documents/frontend/CUSTOMER_SEARCH.md) combines product keywords/category with exact Decimal price bounds and stock, and provides native name/price/publication sorting. Store search combines keywords with seller display name/location and uses signed keysets for name/date sorting and full-scope counts. The controls apply explicitly, preserve URL criteria and keep reads separate from activity and wallet/order commands. Deploy the new frontend with the matching backend schema; older clients retain their existing directory ID pagination.

[Navigation](../NAVIGATION.md)
