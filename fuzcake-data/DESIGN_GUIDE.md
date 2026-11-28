[Navigation](../NAVIGATION.md)

# Brand and namecard design guide

Use distinct visual identities for each provider rather than recoloring one generic card. Keep the official Google Material or Lucide icon as a separate asset with its original geometry. Identity comes from the name, typography, layout, palette, spacing and surfaces. Do not draw custom icon substitutes or use emoji/text characters as icons.

A payment method card presents the brand name, bank/card or wallet type, fictional account-holder display name and a short invented ending/reference. It must never require a real card number, CVV, PIN, password or OTP. A delivery card presents the service name, service area and declared conditions where available. Selection, focus, disabled and loading states must be clearly distinct from the brand artwork.

Use the proposed display font for the wordmark or short headings and a readable complementary text face for amounts, labels and instructions. Use tabular numerals where available. Do not use Arial, Times New Roman, Montserrat (including the requested spelling “monsterat”), Public Sans, Quicksand/Quick Sand, Satoshi or their fallback substitutions for these brand designs. Do not rely on common system fallback fonts to claim the intended identity has been delivered. Supply properly licensed fonts and a deliberate readable fallback when artwork is implemented.

The rendered namecards use Cormorant Garamond, Fraunces, Unbounded, Oxanium, Chivo, Prata, Syne, Bodoni Moda, Bricolage Grotesque and Archivo Black. Source files and original notices are recorded in the font manifest. Review any later combinations at desktop/mobile sizes and rerender the original compositions when their styling changes.

Maintain text contrast, focus visibility, keyboard/touch selection and a stable card size. Avoid text placed directly over an uncontrolled gradient, tiny account labels or an amount styled so elaborately it becomes difficult to read. Motion should be subtle and honor reduced motion. Show the fictional/simulated nature clearly in the top-up flow without inserting “demo/test/example” into every provider or address name.

## Brand descriptions

Give each brand a distinct introduction describing its audience, purpose and character. Use `description` for that introduction and `specialty` for a short identifying sentence. Keep both separate from the tagline and visual design brief. Do not replace meaningful copy with a palette, repeated name or a generic paragraph shared by every provider.

Descriptions are brand positioning, not runtime capability declarations. Do not infer interest rates, insurance, instant transfers, delivery deadlines or fees from a brand name. In Fuzcake, retain the fictional context without adding “demo/test/example” to the brand's name. The application reads its actual supported actions and conditions separately.

Display the specialty where space is limited and make the full description available in an accessible About/Info area or detail view. Financial obligations and delivery conditions remain visible directly; brand copy does not replace them. Keep the canonical copy in catalog/brands.json and update BRANDS alongside it.

[Navigation](../NAVIGATION.md)
