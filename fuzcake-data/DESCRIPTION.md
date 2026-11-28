[Navigation](../NAVIGATION.md)

# Fuzcake Universe

Fuzcake Universe is a reusable collection of fictional people, addresses, financial brands and delivery brands owned by [rango-udi](https://github.com/rango-udi). It supplies meaningful content for prototypes, demonstrations and applications without claiming that a fictional provider is connected to a bank or carrier. The project consuming the collection chooses its platform name and sector; TCG is one consuming profile.

The original material is available under [CC BY 4.0](LICENSE). Keep the [attribution](ATTRIBUTION.md) when reusing or adapting it. Project software retains its own license.

## Collection layout

- [Brand catalog](catalog/brands.json): eleven stable brand IDs, names, individual English descriptions, specialties, taglines, palettes, official icon references, proposed display typefaces and detailed identity briefs.
- [Payment source cards](catalog/payment-methods.json): three bank-card identities and four wallet identities with fictional holders and short display endings; no real payment credentials. The consuming setup binds each created source to its proper account.
- [Account types](ACCOUNT_TYPES.md): the fuzcake email account identity, its separation from platform roles and its optional shared-sign-in direction; [machine-readable descriptor](catalog/account-types.json).
- [Personas](catalog/personas.json): the 200 fictional people in the approved requirements; no passwords, bank credentials or consent records.
- [Addresses](catalog/addresses.json): six coherent fictional address identities, including Tophat Street and Fuzzy Future Street; each consuming app maps the fields its address system requires.
- [Brand guide](BRANDS.md) and [design guide](DESIGN_GUIDE.md): composition, distinct brand character and accessible usage.
- [Reusable namecards](NAMECARDS.md): eleven original PNG compositions, renderer hashes and attribution.
- [Provenance](PROVENANCE.md): boundaries between original material, card references, official icons and fonts.

## Reuse and runtime separation

Copy this source collection with its license and attribution. Preserve stable IDs when translating labels; add a new ID for a different brand rather than silently changing the identity behind old transactions. Files are descriptive source material, not an installer or a working payment provider.

`media/uploads/` and `media/fuzcake/uploads/` remain runtime upload locations. The card source remains at `media/fuzcake/datas/cardList_en.json`; this collection references it rather than duplicating or relicensing it. Branding artwork belongs under `fuzcake-data/assets/` with its own provenance record. The collection includes locally bundled typefaces with original notices, the preserved official Material Symbols subset, and eleven rendered namecard compositions. Catalog artwork status namecard-ready refers to these informative identity faces, not completed payment selection controls or integration with a financial/delivery service.

## Application access

In fuzzy-pancake with the fuzcake profile enabled, the read-only API at `GET /api/fuzcake/brands/` returns public brand identities, and `GET /api/fuzcake/brands/<brand-id>/` returns one identity. These routes use the same source catalog and do not read accounts, seed data or call providers. See [the brand API contract](../documents/modules/FUZCAKE_BRANDS.md) for fields and failure behavior. Other projects may consume the JSON directly without this API.

## Fictional experience policies

[catalog/policies.json](catalog/policies.json) contains eight original English policy texts by rango-udi, covered by this collection’s CC BY 4.0 license and [attribution](ATTRIBUTION.md). They explain the Fuzcake experience and its current limits. They are not legal advice or reviewed terms for a live commercial deployment. Reuse requires adapting the text to the actual service and preserving credit; reading or distributing the source does not record anyone’s acceptance. Runtime publication and immutable acceptance records belong to the consuming installation, not to this reusable dataset.

[Navigation](../NAVIGATION.md)
