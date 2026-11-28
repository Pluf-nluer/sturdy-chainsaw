// Copyright (C) 2026 cxtra contributors.
// SPDX-License-Identifier: AGPL-3.0-only
import React, {useEffect, useState} from "react";
import {Alert, Badge, Button, Card, Checkbox, Form, Input, Modal, Select, Steps, Table} from "antd";
import MaterialIcon from "../MaterialIcon";
import * as api from "../api/marketplace/seller";
import {useResource, Resource, Feedback, Status, money, date} from "./shared";
const stages = ["NEW", "ACCEPTED", "PACKING", "READY_FOR_HANDOVER", "HANDED_OVER"];
const labels = {NEW:"Awaiting confirmation", ACCEPTED:"Accepted", PACKING:"Packing", READY_FOR_HANDOVER:"Ready for carrier", HANDED_OVER:"Handed to carrier"};
const nextLabel = {NEW:"Accept order", ACCEPTED:"Start packing", PACKING:"Mark ready for carrier", READY_FOR_HANDOVER:"Record handover"};
const holdText = {REFRESH_REQUIRED:"Refresh this order before updating it.", CANCELLATION_REVIEW_REQUIRED:"A cancellation needs review.", ORDER_REQUIRES_REVIEW:"The platform must review this order.", STORE_SUSPENDED:"Shop activity is suspended.", NATIVE_STATE_REQUIRES_REVIEW:"The order status requires review.", BUYER_RECEIPT_ALREADY_CONFIRMED:"The customer has already confirmed receipt."};
export function SellerOrders({active = true, summary, carriers = []}) {
  const [status,setStatus] = useState("");
  const [search,setSearch] = useState("");
  const [query,setQuery] = useState("");
  const [pages,setPages] = useState([undefined]);
  const cursor = pages.at(-1);
  const r = useResource(() => api.sellerOrders(cursor,status,query), [cursor,status,query]);
  const [working,setWorking] = useState(null);
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState();
  const [notice,setNotice] = useState("");
  useEffect(() => {const timer=setTimeout(()=>{setQuery(search.trim());setPages([undefined]);},300);return()=>clearTimeout(timer);}, [search]);
  useEffect(() => {
    const refresh=()=>{if(active && !busy && !working && !r.loading && document.visibilityState !== "hidden")r.reload();};
    const timer=setInterval(refresh,30000);window.addEventListener("focus",refresh);
    return()=>{clearInterval(timer);window.removeEventListener("focus",refresh);};
  },[active,busy,working,r.loading,r.reload]);
  function filter(value) {setStatus(value);setPages([undefined]);}
  function reload() {r.reload();summary?.reload();}
  async function open(row) {
    setWorking(row);setBusy(true);setError();setNotice("");
    try {const result=await api.refreshSellerOrder(row.id);setWorking(result.order || await api.sellerOrder(row.id));reload();}
    catch(e){setError(e);}
    finally{setBusy(false);}
  }
  async function advance(values) {
    if (busy || !working?.canAdvance) return;
    setBusy(true);setError();setNotice("");
    const {confirmed,...input}=values;
    if (working.status === "READY_FOR_HANDOVER" && working.selectedCarrierCode) input.carrier=working.selectedCarrierCode;
    try {
      const result=await api.advanceOrder({...input,id:working.id,status:stages[stages.indexOf(working.status)+1],
        expectedRevision:working.revision,expectedSnapshotRevision:working.snapshotRevision,
        clientReference:crypto.randomUUID(),operationsConfirmed:confirmed === true});
      setWorking(result.order || await api.sellerOrder(working.id));
      setNotice("Order updated. The customer can see the preparation progress.");reload();
    } catch(e){setError(e);}
    finally{setBusy(false);}
  }
  const counts=summary?.data;
  return <div className="seller-order-inbox">
    <div className="seller-order-heading"><div><h2>Order inbox</h2><p className="muted">New orders appear here automatically. Confirm each order, prepare the items, then record handover.</p></div>
      <Button icon={<MaterialIcon name="refresh" />} loading={r.loading} onClick={reload}>Refresh orders</Button></div>
    <Feedback error={summary?.error} />
    <div className="seller-order-counts" aria-label="Order totals">
      {[ ["new","Awaiting confirmation","NEW"], ["preparing","Being prepared","PREPARING"], ["ready","Ready for carrier","READY_FOR_HANDOVER"], ["total","All orders",""] ].map(([key,label,value])=>
        <button key={key} onClick={()=>filter(value)}><span>{label}</span><strong>{counts?.[key] ?? "—"}</strong></button>)}
    </div>
    {counts?.new > 0 && <Alert className="feedback" type="info" message={`${counts.new} order${counts.new === 1 ? "" : "s"} awaiting confirmation`}
      description="Open an order to review its items and accept it. Counts cover all shop orders; filters apply to the list."
      action={<Button onClick={()=>{setSearch("");setQuery("");filter("NEW");}}>Show awaiting orders</Button>} />}
    <div className="seller-order-filters">
      <Input autoComplete="off" aria-label="Search seller orders" placeholder="Search order number, item or SKU" maxLength={120} value={search} allowClear onChange={e=>setSearch(e.target.value)} prefix={<MaterialIcon name="search" />} />
      <Select aria-label="Order preparation status" value={status} onChange={filter} options={[{value:"",label:"All preparation statuses"},{value:"PREPARING",label:"Being prepared"},...stages.map(value=>({value,label:labels[value]}))]} />
      <span className="muted">Newest orders first · checks every 30 seconds while open</span>
    </div>
    <Resource resource={r}>{page=><>
      <Table rowKey="id" pagination={false} dataSource={page.items} scroll={{x:880}}
        locale={{emptyText:"No orders match these filters."}}
        rowClassName={row=>row.status === "NEW" ? "seller-order-new" : ""}
        columns={[
          {title:"Order",render:(_,row)=><div><b>#{row.number}</b>{row.status === "NEW" && <Badge status="processing" text="Needs confirmation" />}<p className="muted">{row.createdAt ? new Date(row.createdAt).toLocaleString() : "Date unavailable"}</p></div>},
          {title:"Your shop’s items",render:(_,row)=><div>{row.lines?.length ? row.lines.map((line,index)=><p key={index}><b>{line.productName}</b> × {line.quantity}<br/><span className="muted">{line.sku} · {money(line.unitPrice?.gross)} each · {money(line.totalPrice?.gross)} total</span></p>) : <p>{row.itemCount} item{row.itemCount === 1 ? "" : "s"} · Open to refresh details</p>}</div>},
          {title:"Preparation",render:(_,row)=><div><Status value={row.status} />{row.holdReasons?.filter(v=>v !== "REFRESH_REQUIRED").length > 0 && <p className="order-hold">Needs review before processing</p>}</div>},
          {title:"Delivery",render:(_,row)=><div>{row.carrier && ![row.selectedCarrierCode,row.selectedCarrierName].includes(row.carrier) ? row.carrier : row.selectedCarrierName || row.carrier || "Not selected"}{row.trackingNumber && <p>{row.trackingNumber}</p>}</div>},
          {title:"Action",render:(_,row)=><Button type={row.status === "NEW" ? "primary" : "default"} icon={<MaterialIcon name="receipt_long" />} onClick={()=>open(row)} disabled={busy}>Manage order #{row.number}</Button>}
        ]} />
      <div className="pagination">
        <span>Page {pages.length}</span>
        <Button icon={<MaterialIcon name="chevron_left" />} disabled={pages.length === 1 || r.loading} onClick={()=>setPages(pages.slice(0,-1))}>Previous</Button>
        <Button icon={<MaterialIcon name="chevron_right" />} disabled={!page.hasNextPage || r.loading} onClick={()=>setPages([...pages,page.endId])}>Next</Button>
      </div>
    </>}</Resource>
    <Modal title={`Manage order #${working?.number || ""}`} open={!!working} width={760} onCancel={()=>{if(!busy){setWorking(null);setError();}}} footer={null} destroyOnHidden>
      <Feedback error={error} success={notice} />
      {working && <>
        <Steps size="small" className="feedback" current={stages.indexOf(working.status)} items={stages.map(value=>({title:labels[value]}))} />
        <div className="seller-order-modal-lines">{working.lines?.map((line,index)=><article key={index}><div><b>{line.productName}</b><p>{line.variantName} · {line.sku} · Quantity: {line.quantity} × {money(line.unitPrice?.gross)}</p></div><strong>{money(line.totalPrice?.gross)}</strong></article>)}</div>
        <p className="muted">Only your shop’s items are shown. Preparation updates do not confirm payment or native fulfillment.</p>
        {!!working.holdReasons?.length && <Alert type="warning" className="feedback" message="Check before updating" description={working.holdReasons.map(reason=><p key={reason}>{holdText[reason] || reason.toLowerCase().replaceAll("_"," ")}</p>)} />}
        {working.selectedCarrierCode && <Alert className="feedback" type="info" message={`Customer-selected delivery: ${working.selectedCarrierName}`}
          description={<><p>{working.deliveryOptionName}</p><p>{working.deliveryInstructions}</p><p>{working.deliveryFeeNotice}</p><p>The carrier is fixed to the arrangement accepted at checkout.</p></>} />}
        {working.handoverReference && <p>Carrier receipt / handover reference: {working.handoverReference}</p>}
        <Button aria-label="Refresh order details" icon={<MaterialIcon name="refresh" />} loading={busy} onClick={()=>open(working)}>Refresh order details</Button>
        {working.status !== "HANDED_OVER" && <Form key={`${working.id}:${working.revision}`} autoComplete="off" layout="vertical" onFinish={advance}
          initialValues={working.carrierFeeExternal ? {} : {shippingCurrency:working.lines?.[0]?.totalPrice?.gross?.currency}}>
          <Form.Item name="message" label="Update for the customer"><Input.TextArea autoComplete="off" rows={2} /></Form.Item>
          {working.status === "READY_FOR_HANDOVER" && <>
            {working.selectedCarrierCode ? <Form.Item label="Shipping company (agreed at checkout)"><Input aria-label="Agreed shipping company" value={working.selectedCarrierName} readOnly /></Form.Item>
              : <Form.Item name="carrier" label="Shipping company" rules={[{required:true}]} help="This older order has no saved carrier arrangement."><Select options={carriers.map(c=>({value:c.code,label:c.name}))} /></Form.Item>}
            {[ ["trackingNumber","Tracking number (waybill code)"], ...(!working.carrierFeeExternal ? [["shippingFee","Actual shipping fee"],["shippingCurrency","Currency"]] : []), ["handoverReference","Carrier receipt / handover reference"] ].map(([name,label])=><Form.Item key={name} name={name} label={label} rules={[{required:true,whitespace:true}]}><Input autoComplete="off" maxLength={255} /></Form.Item>)}
          </>}
          <Form.Item name="confirmed" valuePropName="checked" rules={[{validator:(_,v)=>v ? Promise.resolve() : Promise.reject(Error("Confirm the actual preparation action."))}]}><Checkbox>I confirm this update reflects the actual preparation or handover.</Checkbox></Form.Item>
          <Button aria-label={nextLabel[working.status]} type="primary" htmlType="submit" loading={busy} disabled={!working.canAdvance}>{nextLabel[working.status]}</Button>
        </Form>}
      </>}
    </Modal>
  </div>;
}
