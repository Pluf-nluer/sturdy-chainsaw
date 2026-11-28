// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React from "react";
import { ArrowUpRight, Store, Gavel, Layers3 } from "lucide-react";
import { browseProducts } from "../api/marketplace/catalog";
import { useResource, Resource, ProductImage, ProductGrid } from "./shared";

export default function Home() {
  const products = useResource(() => browseProducts({first: 8}));
  const items = products.data?.edges?.map(edge => edge.node) || [];
  return <div className="discovery-home">
    <section className="editorial-hero">
      <div className="editorial-copy"><span className="eyebrow">A LITTLE DISCOVERY. A LOT TO LOVE.</span><h1>Your next<br/>great find.</h1><p>Explore independent stores, discover something special, and make it yours.</p><a className="primary-link" href="#/browse">Explore the marketplace <ArrowUpRight size={18}/></a></div>
      <div className="editorial-products">{items.slice(0,2).map((product,index)=><a className={"editorial-product item-"+index} key={product.id} href={"#/product/"+encodeURIComponent(product.id)}><ProductImage product={product}/><span>{product.name}</span></a>)}{!items.length&&<div className="editorial-empty"><Layers3 size={70} strokeWidth={1}/><span>Something special is waiting to be discovered.</span></div>}</div>
    </section>
    <div className="discovery-shortcuts">{[[Store,"Meet the stores","Independent sellers. Individual stories.","/shops"],[Gavel,"Join an auction","Find a session and follow the bidding.","/auctions"],[Layers3,"Grading, made clear","Explore services for your collection.","/grading"]].map(([Icon,title,copy,url])=><a key={url} href={"#"+url}><Icon size={24} strokeWidth={1.5}/><div><b>{title}</b><p>{copy}</p></div><ArrowUpRight size={17}/></a>)}</div>
    <section className="home-arrivals"><div className="home-section-heading"><div><span className="eyebrow">EXPLORE THE MARKETPLACE</span><h2>A closer look.</h2></div><a href="#/browse">View all products <ArrowUpRight size={16}/></a></div><Resource resource={products}>{() => <ProductGrid products={items}/>}</Resource></section>
  </div>;
}
