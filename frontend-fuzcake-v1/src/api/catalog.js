// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Public read projections only. Saleor remains authoritative for visibility and money. */
import { sessionRequest, SessionFailure } from "./session";
const text = (v) => typeof v === "string" && v.length > 0;
const money = (v) =>
  v === null ||
  (v &&
    typeof v.amount === "string" &&
    /^(0|[1-9]\d*)(\.\d+)?$/.test(v.amount) &&
    /^[A-Z]{3}$/.test(v.currency) &&
    Number.isFinite(Number(v.amount)));
export const productFields =
  "id name slug description category{id name slug} thumbnailUrl thumbnailAlt media{id url alt} priceFrom{amount currency} priceTo{amount currency} availability variants{id name} store{id name slug description seller{displayName}}";
const storeFields =
  "id name slug description country shippingPolicy returnPolicy logoUrl logoAlt sellerDisplayName";
export async function catalogRead(query, variables = {}) {
  const body = await sessionRequest("/graphql/", { query, variables });
  if (body.errors || !body.data) {
    const issue = body.errors?.[0];
    const error = new SessionFailure(
      issue?.extensions?.code === "NOT_FOUND"
        ? "This item is no longer available. Return to the collection to find another."
        : issue?.extensions?.code === "CONFLICT"
          ? "These results need a fresh start. Open the first page and try again."
          : issue?.extensions?.code === "VALIDATION_INVALID"
            ? "Some search options couldn’t be applied. Check your filters and try again."
            : "We couldn’t load this collection. Please try again.",
    );
    error.code = issue?.extensions?.code;
    throw error;
  }
  return body.data;
}
export function validateProduct(p) {
  if (
    !p ||
    !["id", "name", "slug"].every((k) => text(p[k])) ||
    !money(p.priceFrom) ||
    !money(p.priceTo) ||
    ![null, "IN_STOCK", "LOW_STOCK", "OUT_OF_STOCK"].includes(p.availability) ||
    !(p.media === null || Array.isArray(p.media)) ||
    !(p.variants === null || Array.isArray(p.variants)) ||
    (p.variants &&
      !p.variants.every(
        (v) => v && text(v.id) && typeof v.name === "string",
      )) ||
    (p.category && !["id", "name", "slug"].every((k) => text(p.category[k])))
  )
    throw new SessionFailure(
      "Product details are incomplete. Please try again.",
    );
  if (
    p.store &&
    (!text(p.store.slug) ||
      !text(p.store.name) ||
      !text(p.store.seller?.displayName))
  )
    throw new SessionFailure(
      "Seller details are unavailable. Please try again.",
    );
  // Do not retain unknown response keys, stock counts or legacy public usernames.
  return {
    id: p.id,
    name: p.name,
    slug: p.slug,
    description: typeof p.description === "string" ? p.description : "",
    category: p.category && {
      id: p.category.id,
      name: p.category.name,
      slug: p.category.slug,
    },
    thumbnailUrl: p.thumbnailUrl,
    thumbnailAlt: p.thumbnailAlt,
    media: (p.media || [])
      .filter((m) => m && text(m.url))
      .map((m) => ({ id: m.id, url: m.url, alt: m.alt })),
    priceFrom: p.priceFrom,
    priceTo: p.priceTo,
    availability: p.availability,
    variants: (p.variants || []).map((v) => ({ id: v.id, name: v.name })),
    store: p.store && {
      id: p.store.id,
      name: p.store.name,
      slug: p.store.slug,
      description: p.store.description,
      seller: { displayName: p.store.seller.displayName },
    },
  };
}
function productPage(page, local = false) {
  const rows = local
    ? page?.products
    : Array.isArray(page?.edges)
      ? page.edges.map((e) => e?.node)
      : null;
  const end = local ? page?.endId : page?.endCursor;
  if (
    !Array.isArray(rows) ||
    typeof page.hasNextPage !== "boolean" ||
    (page.hasNextPage && !text(end))
  )
    throw new SessionFailure(
      "The next results could not be confirmed. Please try again.",
    );
  return {
    rows: rows.map(validateProduct),
    end,
    hasNext: page.hasNextPage,
    total:
      Number.isInteger(page.totalCount) && page.totalCount >= 0
        ? page.totalCount
        : null,
  };
}
export async function browseSettings() {
  const data = (
    await catalogRead(
      "{publicConfig{catalogBrowsing{defaultPageSize maxPageSize searchMaxLength priceDigits priceDecimals}}}",
    )
  ).publicConfig?.catalogBrowsing;
  if (
    !data ||
    !["defaultPageSize", "maxPageSize", "searchMaxLength"].every(
      (k) => Number.isInteger(data[k]) && data[k] > 0,
    ) ||
    data.defaultPageSize > data.maxPageSize ||
    !Number.isInteger(data.priceDigits) ||
    data.priceDigits < 1 ||
    data.priceDigits > 24 ||
    !Number.isInteger(data.priceDecimals) ||
    data.priceDecimals < 0 ||
    data.priceDecimals > 6 ||
    data.priceDecimals >= data.priceDigits
  )
    throw new SessionFailure(
      "Browsing options are unavailable. Please try again.",
    );
  return data;
}
export async function products({
  search = "",
  category = null,
  order = "NAME_ASC",
  after = null,
  first,
  minimumPrice = "",
  maximumPrice = "",
  stock = "",
} = {}) {
  const advanced = {};
  if (minimumPrice !== "") advanced.minimum = minimumPrice;
  if (maximumPrice !== "") advanced.maximum = maximumPrice;
  if (stock) advanced.stock = stock;
  return productPage(
    (
      await catalogRead(
        "query BrowseProducts($search:String,$category:ID,$order:ProductOrder!,$after:String,$first:Int,$minimum:Decimal,$maximum:Decimal,$stock:ProductStockFilter){products(search:$search,categoryId:$category,order:$order,after:$after,first:$first,minimumPrice:$minimum,maximumPrice:$maximum,stock:$stock,includeTotal:true){edges{cursor node{" +
          productFields +
          "}} hasNextPage endCursor totalCount}}",
        { search, category, order, after, first, ...advanced },
      )
    ).products,
  );
}
export async function product(id) {
  const p = (
    await catalogRead(
      "query ProductDetails($id:ID!){product(id:$id){" + productFields + "}}",
      { id },
    )
  ).product;
  return p === null ? null : validateProduct(p);
}
export async function categories(after = null) {
  const page = (
    await catalogRead(
      "query BrowseCategories($after:String){categories(after:$after){edges{node{id name slug}} hasNextPage endCursor}}",
      { after },
    )
  ).categories;
  if (
    !page ||
    !Array.isArray(page.edges) ||
    typeof page.hasNextPage !== "boolean" ||
    (page.hasNextPage && !text(page.endCursor)) ||
    !page.edges.every((e) => e.node && text(e.node.id) && text(e.node.name))
  )
    throw new SessionFailure("Categories are unavailable. Please try again.");
  return {
    rows: page.edges.map((e) => e.node),
    end: page.endCursor,
    hasNext: page.hasNextPage,
  };
}
export function validateStore(s) {
  if (
    !s ||
    !["id", "name", "slug", "sellerDisplayName"].every((k) =>
      text(String(s[k] ?? "")),
    )
  )
    throw new SessionFailure(
      "Store details are unavailable. Please try again.",
    );
  return Object.fromEntries(storeFields.split(" ").map((k) => [k, s[k]]));
}
export async function stores({
  search = "",
  after = null,
  first,
  seller = "",
  country = "",
  order = "DIRECTORY",
} = {}) {
  const p = (
    await catalogRead(
      "query BrowseStores($search:String,$after:String,$first:Int,$seller:String,$country:String,$order:StoreDirectoryOrder!){storeDirectory(search:$search,after:$after,first:$first,seller:$seller,country:$country,order:$order,includeTotal:true){stores{" +
        storeFields +
        "} hasNextPage endCursor totalCount}}",
      { search, after, first, seller, country: country || null, order },
    )
  ).storeDirectory;
  if (
    !p ||
    !Array.isArray(p.stores) ||
    typeof p.hasNextPage !== "boolean" ||
    (p.hasNextPage && !text(p.endCursor))
  )
    throw new SessionFailure(
      "Store results are unavailable. Please try again.",
    );
  return {
    rows: p.stores.map(validateStore),
    end: p.endCursor,
    hasNext: p.hasNextPage,
    total:
      Number.isInteger(p.totalCount) && p.totalCount >= 0 ? p.totalCount : null,
  };
}
export async function catalogCurrency() {
  const value = (await catalogRead("{catalogSearchCurrency}"))
    .catalogSearchCurrency;
  if (
    value !== null &&
    (typeof value !== "string" || !/^[A-Z]{3}$/.test(value))
  )
    throw new SessionFailure(
      "Price options are unavailable. Please try again.",
    );
  return value;
}
export async function storeCountries() {
  const values = (await catalogRead("{storeCountries}")).storeCountries;
  if (
    !Array.isArray(values) ||
    !values.every((v) => typeof v === "string" && /^[A-Z]{2}$/.test(v))
  )
    throw new SessionFailure(
      "Store locations are unavailable. Please try again.",
    );
  return [...new Set(values)];
}
export async function store(slug) {
  const s = (
    await catalogRead(
      "query StoreDetails($slug:String!){store(slug:$slug){" +
        storeFields +
        "}}",
      { slug },
    )
  ).store;
  return s === null ? null : validateStore(s);
}
export async function storeProducts(slug, after = null, first) {
  return productPage(
    (
      await catalogRead(
        "query StoreCollection($slug:String!,$after:UUID,$first:Int){storeProducts(slug:$slug,afterId:$after,first:$first){products{" +
          productFields +
          "} endId hasNextPage}}",
        { slug, after, first },
      )
    ).storeProducts,
    true,
  );
}
export function plainDescription(value) {
  let source = value;
  try {
    const data = JSON.parse(value);
    if (data && Array.isArray(data.blocks))
      source = data.blocks
        .map((b) =>
          typeof b.data?.text === "string"
            ? b.data.text
            : Array.isArray(b.data?.items)
              ? b.data.items.filter((i) => typeof i === "string").join("\n")
              : "",
        )
        .filter(Boolean)
        .join("\n\n");
  } catch {}
  return String(source || "")
    .replace(/<[^>]*>/g, "")
    .replace(
      /&(amp|lt|gt|quot|apos|nbsp);/g,
      (_, key) =>
        ({ amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " " })[key],
    );
}
export function priceLabel(p) {
  if (!p.priceFrom) return "Price currently unavailable";
  const format = (m) => {
    try {
      return new Intl.NumberFormat("en-GB", {
        style: "currency",
        currency: m.currency,
        maximumFractionDigits: m.currency === "VND" ? 0 : 2,
      }).format(m.amount);
    } catch {
      return `${m.amount} ${m.currency}`;
    }
  };
  if (p.priceTo && p.priceTo.currency !== p.priceFrom.currency)
    return "Price currently unavailable";
  return p.priceTo && p.priceTo.amount !== p.priceFrom.amount
    ? `${format(p.priceFrom)} – ${format(p.priceTo)}`
    : format(p.priceFrom);
}
export function mediaUrl(value) {
  if (typeof value !== "string" || !value || value.startsWith("//"))
    return null;
  try {
    const url = new URL(value, window.location.origin);
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.username ||
      url.password
    )
      return null;
    const local =
      !/^[a-z]+:/i.test(value) ||
      ["localhost", "127.0.0.1", "saleor", "0.0.0.0"].includes(url.hostname);
    if (local && url.pathname.startsWith("/media/"))
      return "/saleor-media/" + url.pathname.slice(7);
    if (local && url.pathname.startsWith("/thumbnail/"))
      return "/saleor-thumbnail/" + url.pathname.slice(11) + url.search;
    if (url.origin === window.location.origin || url.protocol === "https:")
      return url.href;
    return null;
  } catch {
    return null;
  }
}
