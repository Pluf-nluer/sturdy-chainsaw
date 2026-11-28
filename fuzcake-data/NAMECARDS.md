[Navigation](../NAVIGATION.md)

# Reusable brand namecards

## Contents

[The namecard manifest](assets/namecards/manifest.json) lists eleven original 1280 by 800 PNG compositions. Each has its own typography, palette, spacing and official icon. Original composition owner: rango-udi. Use the [collection attribution](ATTRIBUTION.md) and [CC BY 4.0 license](LICENSE); retain the separately supplied icon and font notices.

Copy this collection with its assets and notices when reusing a card in another project. The images are informative brand identity faces, not payment cards with account credentials. They do not show real card numbers or authorize payments, shipping, account access or a change in provider configuration.

| Brand | Original namecard |
|---|---|
| fuzcake Wallet | [PNG](assets/namecards/fuzcake-wallet.png) |
| Treasurarity Bank | [PNG](assets/namecards/treasurarity-bank.png) |
| United Pantry Bank | [PNG](assets/namecards/united-pantry-bank.png) |
| Delivas Bank | [PNG](assets/namecards/delivas-bank.png) |
| QuantumGem | [PNG](assets/namecards/quantumgem.png) |
| OneCard | [PNG](assets/namecards/onecard.png) |
| VelvetR | [PNG](assets/namecards/velvetr.png) |
| Limy | [PNG](assets/namecards/limy.png) |
| fuzcake Delivery | [PNG](assets/namecards/fuzcake-delivery.png) |
| SweetLemon Delivery | [PNG](assets/namecards/sweetlemon-delivery.png) |
| UltraFazt Delivery | [PNG](assets/namecards/ultrafazt-delivery.png) |

## Provenance and rights

The manifest records each file hash, dimensions, source-renderer hashes, browser version, typeface and official icon identity. Font files are unchanged and retain their OFL notices under assets/fonts. Lucide's ISC notice and the original Material Symbols source/Apache notice are included under assets/icons. The Material subset is an unchanged third-party asset; it is not a reused builtin dataset or interface layout.

The original image composition is reusable under the collection license. This does not transfer ownership of the font software or official icon geometry to rango-udi. Copying an asset must not imply endorsement by an actual bank, carrier, font designer or icon author. The live frontend component is software under its own AGPL license; reusing these PNG compositions does not require copying that component.

## Regeneration

From frontend-fuzcake-v1, run `npm run export:namecards` with the Brand Library and real API available, then `npm run check:assets`. Keep the renderer source, canonical copy, font/icon manifests, exported bytes and public notice copies together. A change to namecard styling or fonts requires rerendering; the asset checker rejects stale source hashes or missing notices.

[Navigation](../NAVIGATION.md)
