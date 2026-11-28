[Navigation](../../NAVIGATION.md)

# Fuzcake brand catalog

## Purpose and source

The public catalog describes fictional Fuzcake Universe identities. It reads [brands.json](../../fuzcake-data/catalog/brands.json), with descriptions and specialties documented in [BRANDS](../../fuzcake-data/BRANDS.md). One source serves both list and detail; no brand rows are seeded into the database. Data retains its [CC BY 4.0 license](../../fuzcake-data/LICENSE) and [attribution](../../fuzcake-data/ATTRIBUTION.md), separate from software licensing.

A description introduces the brand's intended audience, purpose and distinctive character. A specialty is a short identifying sentence. A tagline is a brand expression. The design brief concerns visual composition. Display descriptions as text, never trusted HTML. Fictional brand positioning does not configure payment features, prices, shipping terms or guarantees.

## HTTP contract

| Request | Access | Success | Failure |
|---|---|---|---|
| `GET /api/fuzcake/brands/` | Public when FUZCAKE_ENABLED=true | 200 with collection, owner, license, brands | 404 when disabled; 503 when the packaged source is unavailable or invalid |
| `GET /api/fuzcake/brands/<brand-id>/` | Same gate; stable brand ID | 200 with one brand object | 404 when disabled or ID is unknown; 503 when source is invalid |
| Other methods | No write method | None | 405 |

Responses use `Cache-Control: no-store`. Query parameters do not select a file, user, wallet, payment source or permission. There is no pagination for this small, packaged identity catalog, and no network fetch. A disabled profile is checked before any catalog read.

The list envelope contains string fields `collection`, `owner`, `license`, and an array `brands`. The detail envelope contains `brand`. Each public brand has the following fields:

| Field | Type and requirement | Meaning and bounds |
|---|---|---|
| id | Required string | Stable lowercase ID with alphanumeric segments joined by hyphens; unique; at most 300 characters |
| name | Required string | Brand display name, not the holder's identity; nonblank, at most 300 characters |
| kind | Required string | platform-wallet, bank, external-wallet, platform-delivery or seller-delivery |
| description | Required string | Individual brand introduction; nonblank, at most 2,000 characters; distinct across brands |
| specialty | Required string | Short identifying sentence; nonblank, at most 300 characters; distinct across brands |
| tagline | Required string | Brand expression; nonblank, at most 300 characters |
| fictional | Required boolean | Always true in this catalog |
| icon | Required object | `library` is Lucide or Google Material; `name` identifies an official icon. Raw source URLs and arbitrary source fields are not returned |
| palette | Required object | `primary` and `surface` are six-digit hexadecimal colors prefixed with # |
| displayFont | Required string | Specified display typeface, at most 300 characters; consumers must deliver its corresponding licensed font asset |
| designBrief | Required string | Visual identity instructions; nonblank, at most 2,000 characters |
| artworkStatus | Required string | Source declaration of artwork status, at most 300 characters; namecard-ready identifies rendered identity faces, not payment controls or completed integration |

Fields are required in the packaged source, not HTTP request input. Missing, null, nonstring and blank text are invalid. Unknown source fields are excluded by the public projection. A malformed or incomplete catalog fails as a whole; it does not return an empty success or a misleading partial set of brands. Catalog schema version is the integer 1; additive fields preserve existing IDs and fields.

## Errors, privacy and side effects

An unknown brand returns “This brand could not be found.” Invalid or missing source returns “Brand information is temporarily unavailable. Please try again later.” Parse details, file paths and raw source content are not included in the response. The endpoint neither selects a persona nor returns card holders, account balances, payment references, bank tokens or credentials.

Public reads do not use the database, write activity, generate consent, seed records, contact providers or perform payments. A name or description never grants access to a financial or delivery action. An API read is not an endorsement of the fictional provider or proof of a real connection.

## Packaging and maintenance

The backend image copies fuzcake-data into `/app/fuzcake-data/`, keeping its license and notices. In a source checkout, the reader uses the source-root sibling of backend. The path is chosen by the application, not an HTTP argument. An existing packaged directory takes precedence; an invalid file there is not replaced silently with a fallback identity catalog.

Update brands.json and BRANDS together. Keep IDs stable, retain attribution and review public text separately from design instructions. Consumers of other projects may read the JSON directly without requiring this API. The backend tests forbid database access while exercising the actual list/detail HTTP routes and malformed-source paths.

[Navigation](../../NAVIGATION.md)
