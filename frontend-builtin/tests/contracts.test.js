// Copyright (C) 2026 cxtra contributors.
// SPDX-License-Identifier: AGPL-3.0-only
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { buildSchema, parse, validate } from 'graphql';
const schema=buildSchema(fs.readFileSync(new URL('../src/api/schema.graphql',import.meta.url),'utf8'));
test('storefront money and checkout documents validate against the backend SDL',()=>{
 const source=fs.readFileSync(new URL('../src/api/marketplace/cart.js',import.meta.url),'utf8');
 const fields=source.match(/cartFields = `([\s\S]*?)`;/)[1];
 for(const name of ['cartDocument','checkoutDocument']) {
  const document=source.match(new RegExp(name+' = `([\\s\\S]*?)`;'))[1].replaceAll('${cartFields}',fields);
  assert.deepEqual(validate(schema,parse(document)),[],name);
 }
});
test('every named storefront operation exists in the generated API catalog',()=>{
 const catalog=JSON.parse(fs.readFileSync(new URL('../src/api/catalog.json',import.meta.url),'utf8'));
 const names=new Set(catalog.map(o=>o.name));
 for(const file of fs.readdirSync(new URL('../src/api/marketplace/',import.meta.url))) {
  const source=fs.readFileSync(new URL('../src/api/marketplace/'+file,import.meta.url),'utf8');
  for(const match of source.matchAll(/call\(['"]([^'"]+)['"]/g)) assert.ok(names.has(match[1]),match[1]);
 }
});

test('all generated documents and domain screen operation names match the backend SDL',()=>{
 const catalog=JSON.parse(fs.readFileSync(new URL('../src/api/catalog.json',import.meta.url),'utf8')); const names=new Set(catalog.map(o=>o.name));
 for(const file of fs.readdirSync(new URL('../src/api/operations/',import.meta.url))){const source=fs.readFileSync(new URL('../src/api/operations/'+file,import.meta.url),'utf8');const document=source.match(/GraphQL \*\/ `([\s\S]*?)`/)[1];assert.deepEqual(validate(schema,parse(document)),[],file);}
 for(const file of fs.readdirSync(new URL('../src/marketplace/',import.meta.url))){const source=fs.readFileSync(new URL('../src/marketplace/'+file,import.meta.url),'utf8');for(const match of source.matchAll(/call\(['"]([^'"]+)['"]/g))assert.ok(names.has(match[1]),match[1]);}
});

test('seller list and mutation selections contain actual unit and line money values',()=>{
 for(const [operation,prefix] of [['mySellerOrders',['items']],['mySellerOrder',[]],['refreshMySellerOrderRecord',['order']],['recordMySellerOrderPreparation',['order']]]) {
  const source=fs.readFileSync(new URL(`../src/api/operations/${operation}.js`,import.meta.url),'utf8');
  const tree=parse(source.match(/GraphQL \*\/ `([\s\S]*?)`/)[1]);
  for(const moneyField of ['unitPrice','totalPrice'])for(const part of ['net','gross'])for(const leaf of ['amount','currency']) {
   let selection=tree.definitions[0].selectionSet;
   for(const name of [operation,...prefix,'lines',moneyField,part,leaf]) {
    const field=selection?.selections.find(item=>item.kind === 'Field' && item.name.value === name);
    assert.ok(field,`${operation}: missing ${moneyField}.${part}.${leaf} (${name})`);
    selection=field.selectionSet;
   }
  }
 }
});

test('admin order detail and refresh include nested order and seller money',()=>{
 for(const [operation,prefix] of [['adminPlatformOrder',[]],['adminRefreshPlatformOrder',['order']]]) {
  const source=fs.readFileSync(new URL(`../src/api/operations/${operation}.js`,import.meta.url),'utf8');
  const tree=parse(source.match(/GraphQL \*\/ `([\s\S]*?)`/)[1]);
  for(const group of ['order','sellers'])for(const field of ['unitPrice','totalPrice']) {
   let selection=tree.definitions[0].selectionSet;
   for(const name of [operation,...prefix,group,'lines',field,'gross','amount']) {
    const node=selection?.selections.find(item=>item.kind === 'Field' && item.name.value === name);
    assert.ok(node,`${operation} missing ${group}.${field}: ${name}`);selection=node.selectionSet;
   }
  }
 }
});
