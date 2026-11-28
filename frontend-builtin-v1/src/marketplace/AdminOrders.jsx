// Copyright (C) 2026 cxtra contributors.
// SPDX-License-Identifier: AGPL-3.0-only
import React, {useEffect,useState,useRef} from "react";
import {Alert,Button,Card,Input,Modal,Select,Table} from "antd";
import * as api from "../api/marketplace/admin";
import MaterialIcon from "../MaterialIcon";
import {useResource,Resource,Feedback,Status,money,date} from "./shared";
export function AdminOrders({active=true,onCancellationQueue}) {
  const [state,setState]=useState("");const [nativeStatus,setNativeStatus]=useState("");
  const [search,setSearch]=useState("");const [query,setQuery]=useState("");const [pages,setPages]=useState([undefined]);
  const inbox=useResource(()=>api.listPlatformOrders({beforeId:pages.at(-1),state:state || undefined,nativeStatus:nativeStatus || undefined,search:query || undefined}),[pages.at(-1),state,nativeStatus,query]);
  const counts=useResource(api.platformOrderSummary);
  const previouslyActive=useRef(active);
  useEffect(()=>{
    if(active && !previouslyActive.current){inbox.reload();counts.reload();}
    previouslyActive.current=active;
  },[active,inbox.reload,counts.reload]);
  const [detail,setDetail]=useState(null);const [busy,setBusy]=useState(false);const [error,setError]=useState();const [notice,setNotice]=useState("");
  useEffect(()=>{const timer=setTimeout(()=>{setQuery(search.trim());setPages([undefined]);},300);return()=>clearTimeout(timer);},[search]);
  function reload(){inbox.reload();counts.reload();}
  useEffect(()=>{
    const refresh=()=>{if(active && !busy && !detail && !inbox.loading && document.visibilityState !== "hidden"){inbox.reload();counts.reload();}};
    const timer=setInterval(refresh,30000);window.addEventListener("focus",refresh);
    return()=>{clearInterval(timer);window.removeEventListener("focus",refresh);};
  },[active,busy,detail,inbox.loading,inbox.reload,counts.reload]);
  async function open(id){setBusy(true);setError();setNotice("");try{setDetail(await api.platformOrder(id));}catch(e){setError(e);}finally{setBusy(false);}}
  async function refresh(){setBusy(true);setError();setNotice("");try{
    const response=await api.refreshPlatformOrder(detail.id);setDetail(response.order);reload();
    setNotice(["SUBMITTING","UNKNOWN"].includes(response.order.state) ? "The outcome is still unresolved. Keep this request; do not create another order." : "Order status updated.");
  }catch(e){setError(e);}finally{setBusy(false);}}
  const filter=value=>{setState(value);setPages([undefined]);};
  return <div className="admin-order-inbox">
    <div className="seller-order-heading"><div><h2>Platform orders</h2><p className="muted">Review all order requests, seller preparation, observed payments and deliveries.</p></div><Button icon={<MaterialIcon name="refresh" />} onClick={reload} loading={inbox.loading}>Refresh orders</Button></div>
    {!detail && <Feedback error={error} />}<Feedback error={counts.error} />
    <div className="seller-order-counts">
      {[["total","All requests",""],["pending","Pending reconciliation","PENDING"],["reviewRequired","Needs review","CREATED_REVIEW_REQUIRED"],["unconfirmed","Unconfirmed orders","CREATED"]].map(([key,label,value])=><button key={key} onClick={()=>{setSearch("");setQuery("");setNativeStatus(key === "unconfirmed" ? "UNCONFIRMED":"");filter(value);}}><span>{label}</span><strong>{counts.data?.[key] ?? "—"}</strong></button>)}
    </div>
    <div className="seller-order-filters">
      <Input autoComplete="off" aria-label="Search platform orders" maxLength={120} allowClear placeholder="Order number, customer or shop" value={search} onChange={e=>setSearch(e.target.value)} prefix={<MaterialIcon name="search" />} />
      <Select aria-label="Order request status" value={state} onChange={filter} options={[{value:"",label:"All requests"},{value:"PENDING",label:"Pending reconciliation"},{value:"CREATED",label:"Created orders"},{value:"CREATED_REVIEW_REQUIRED",label:"Needs review"},{value:"REJECTED",label:"Rejected requests"}]} />
      <Select aria-label="Native order status" value={nativeStatus} onChange={value=>{setNativeStatus(value);setPages([undefined]);}} options={[{value:"",label:"All order statuses"},...['DRAFT','UNCONFIRMED','UNFULFILLED','PARTIALLY_FULFILLED','PARTIALLY_RETURNED','RETURNED','FULFILLED','CANCELED','EXPIRED'].map(value=>({value,label:value.toLowerCase().replaceAll('_',' ')}))]} />
    </div>
    <Resource resource={inbox}>{page=><>
      <Table rowKey="id" pagination={false} scroll={{x:950}} dataSource={page.items} columns={[
        {title:"Order / request",render:(_,row)=><><b>{row.number ? `#${row.number}`:`Request ${row.id}`}</b><p>{date(row.createdAt)}</p></>},
        {title:"Customer",render:(_,row)=><>{row.buyerName}<p className="muted">@{row.buyerUsername}</p></>},
        {title:"Request",dataIndex:"state",render:value=><Status value={value} />},
        {title:"Order status",render:(_,row)=>row.nativeStatus ? <Status value={row.nativeStatus} />:"Not confirmed"},
        {title:"Payment",render:(_,row)=><>{row.paymentMethod}<p>{row.isPaid === null ? "Not observed":row.isPaid ? "Paid (observed)":"Unpaid"}</p></>},
        {title:"Quote / total",dataIndex:"total",render:money},
        {title:"Action",render:(_,row)=><Button loading={busy} onClick={()=>open(row.id)}>Manage request {row.number || row.id}</Button>}
      ]} />
      <div className="pagination"><span>Page {pages.length}</span><Button disabled={pages.length === 1 || inbox.loading} onClick={()=>setPages(pages.slice(0,-1))}>Previous</Button><Button disabled={!page.hasNextPage || inbox.loading} onClick={()=>setPages([...pages,page.endId])}>Next</Button></div>
    </>}</Resource>
    <Modal title={detail?.number ? `Platform order #${detail.number}`:`Order request ${detail?.id || ""}`} open={!!detail} width={900} onCancel={()=>{if(!busy){setDetail(null);setError();}}} footer={null} destroyOnHidden>
      <Feedback error={error} success={notice} />
      {detail && <>
        <div className="service-links"><Status value={detail.state} /><Status value={detail.nativeStatus || "NOT_CREATED"} /><b>{money(detail.total)}</b></div>
        <p>Customer: {detail.buyerName} · @{detail.buyerUsername}</p><p>Reference: {detail.clientReference}</p><p>Last native check: {detail.observedAt ? new Date(detail.observedAt).toLocaleString():"Not observed"}</p>
        {!!detail.attentionReasons?.length && <Alert type="warning" message={detail.attentionReasons.join(" · ")} />}
        {detail.failureCode && <Alert type="warning" message={`Request issue: ${detail.failureCode}`} />}
        <Button aria-label="Refresh or reconcile order" loading={busy} onClick={refresh} icon={<MaterialIcon name="refresh" />}>Refresh / reconcile status</Button>
        <p className="muted">Refresh reads the existing order. It does not create an order, collect payment or change fulfillment.</p>
        {detail.order && <Card title="Items, contact and delivery" className="feedback">
          {detail.order.lines.map((line,index)=><article key={index} className="admin-order-line"><div><b>{line.productName}</b><p>{line.variantName} · {line.sku} · Quantity: {line.quantity}</p></div><span>{money(line.unitPrice?.gross)} each</span><b>{money(line.totalPrice?.gross)}</b></article>)}
          <p>Email: {detail.order.email}</p>
          {['shippingAddress','billingAddress'].map(key=><p key={key}>{key === 'shippingAddress' ? 'Delivery':'Billing'}: {detail.order[key] ? ['firstName','lastName','streetAddress1','streetAddress2','city','postalCode','country','phone'].map(field=>detail.order[key][field]).filter(Boolean).join(' · '):'Not required / unavailable'}</p>)}
          <p>Payment method: {detail.paymentMethod} · Charged (observed): {money(detail.order.totalCharged)}</p>
        </Card>}
        <h3>Shop preparation and tracking</h3>
        {detail.sellers.length ? detail.sellers.map(seller=><Card key={seller.id} title={seller.storeName} className="feedback"><p>{seller.sellerName} · <Status value={seller.status} /></p><p>{seller.quantity} items · {seller.isDemo ? "Demo record" : seller.source === "UNRECORDED" ? "Not yet recorded" : "Recorded preparation"}</p>{seller.lines.map((line,index)=><p key={index}>{line.productName} × {line.quantity} · {money(line.totalPrice?.gross)}</p>)}<p>{seller.carrier || 'No handover recorded'} {seller.trackingNumber && `· ${seller.trackingNumber}`}</p></Card>):<p>No seller slice has been verified for this request.</p>}
        <div className="service-links">{detail.canManageCancellations && <Button onClick={()=>{setDetail(null);onCancellationQueue?.();}}>Open cancellation queue</Button>}{detail.canManageShipments && <a href="#/operations">Shipment operations</a>}</div>
      </>}
    </Modal>
  </div>;
}
