[Navigation](../../NAVIGATION.md)

# Brand Library

## Public module

The source entry at [frontend-fuzcake-v1](../../frontend-fuzcake-v1/BRAND_LIBRARY.md) presents the eleven identities of Fuzcake Universe using the [brand API](../modules/FUZCAKE_BRANDS.md). The layout is written independently from the old builtin marketplace. This is a public informational module; it neither loads an account nor exposes financial actions or role-specific workspaces.

The complete marketplace replacement is a separate integration boundary. The package declares marketplaceReady=false and is not selected by the current launcher. Do not connect a brand-only page as the replacement for the whole commerce application. Use the module's own documented npm commands for development and browser checks.

## Namecards and About

Each namecard presents its name, category, tagline and specialty with its own typeface and composition. The About button opens the full description as plain text. Keep price, fees, obligations and transaction conditions in the actual transaction flow; brand copy does not supply those values or indicate a real provider connection.

The dialog supports keyboard/touch, focus containment, Escape and backdrop dismissal. Focus returns to the original button after the closing animation; if a disabled collection removes that button, the stale details close and focus moves to search, background scrolling is locked and reduced motion is honored. Loading, unavailable profile, retry, empty search and refresh preserve their meaning. Search is not saved to local/session storage or a URL query.

## Policies and accounts

The footer opens Terms, Privacy, the public policy library and Your account. The header also links to the account page. `/register` and `/sign-in` use cookie sessions and the version-bound registration contract described in [LEGAL_POLICIES](../modules/LEGAL_POLICIES.md). These are separate modules; opening the Brand Library does not load a wallet or create policy acceptance.

## Assets and licenses

Fonts, icons and [rendered namecards](../../fuzcake-data/NAMECARDS.md) retain their source manifests and licenses. All ten typefaces are local. Official Lucide shapes are unchanged; About uses the official Material Symbols subset once loaded and a Lucide fallback otherwise. Credits are available through About this world and the footer, with delivered local license files.

Read [font provenance](../../fuzcake-data/assets/fonts/manifest.json), [namecard hashes](../../fuzcake-data/assets/namecards/manifest.json) and the collection's [rights boundary](../../fuzcake-data/PROVENANCE.md) before repackaging. No secret or runtime env belongs in the client build.

## Visual references

- [Desktop collection](../references/brand-ui/DESKTOP.png)
- [Brand details](../references/brand-ui/ABOUT.png)
- [Mobile collection](../references/brand-ui/MOBILE.png)
- [Mobile details](../references/brand-ui/MOBILE_ABOUT.png)

These views use the real read-only brand API and fictional brand source content. Refer to the corresponding versioned update for exact test environments and limitations; screenshots are not proof that all marketplace functions are implemented.

## Liên kết ví

Your wallet mở `/wallet` trong cùng frontend. Trang ví dùng session/CSRF và nguồn nạp theo tài khoản; trang Brand Library vẫn đọc catalog công khai và không tự tải ví hoặc nguồn nạp. Hợp đồng và cấu hình tại [FUZCAKE_WALLET](../modules/FUZCAKE_WALLET.md).

[Navigation](../../NAVIGATION.md)
