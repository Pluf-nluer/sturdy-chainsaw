// Copyright (C) 2026 cxtra contributors.
// SPDX-License-Identifier: AGPL-3.0-only
import React, { useState } from "react";
import { Button, Card, Form, Input, Modal, Select, Table, Tabs } from "antd";
import { AdminOrders } from "./AdminOrders";
import * as api from "../api/marketplace/admin";
import {
  useResource,
  Resource,
  Feedback,
  SectionTitle,
  Status,
  date,
} from "./shared";
export default function Admin() {
  const [cursors, setCursors] = useState({shops:[undefined],accounts:[undefined],sellers:[undefined],cancellations:[undefined]});
  const [tab, setTab] = useState("orders");
  const shops = useResource(() => api.listStores(cursors.shops.at(-1)), [cursors.shops.at(-1)]);
  const accounts = useResource(() => api.listAccounts(cursors.accounts.at(-1)), [cursors.accounts.at(-1)]);
  const queue = useResource(() => api.sellerQueue(cursors.sellers.at(-1)), [cursors.sellers.at(-1)]);
  const cases = useResource(() => api.cancellationQueue(cursors.cancellations.at(-1)), [cursors.cancellations.at(-1)]);
  const [cancellation, setCancellation] = useState();
  const [target, setTarget] = useState();
  const [review, setReview] = useState();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState();
  const pages = (resource, itemsKey, columns) => (
    <Resource resource={resource}>
      {(data) => {
        const items = itemsKey ? data[itemsKey] : data;
        const key = resource === shops ? "shops" : resource === accounts ? "accounts" : resource === queue ? "sellers" : "cancellations";
        const history = cursors[key];
        const update = value => setCursors(previous => ({...previous,[key]:value}));
        return (
          <>
            <Table
              rowKey="id"
              pagination={false}
              dataSource={items}
              columns={columns}
            />
            <div className="pagination">
              <span>Page {history.length}</span>
              <Button disabled={history.length === 1} onClick={() => update(history.slice(0,-1))}>Previous page</Button>
              {(data.hasNextPage || (!itemsKey && items.length === 30)) && (
                <Button
                  onClick={() =>
                    update([...history,data.endId || Number(items.at(-1).id)])
                  }
                >
                  Next page
                </Button>
              )}
            </div>
          </>
        );
      }}
    </Resource>
  );
  return (
    <section className="market-section">
      <SectionTitle eyebrow="PLATFORM OPERATIONS" title="Administration" />
      <p className="muted">
        Changes apply to real marketplace records. Access is checked for each
        action.
      </p>
      <Feedback error={error} />
      <Tabs
        activeKey={tab}
        onChange={(v) => {
          setTab(v);
          ({shops,accounts,sellers:queue,cancellations:cases})[v]?.reload();
        }}
        items={[
          {key:"orders",label:"Orders",children:<AdminOrders active={tab === "orders"} onCancellationQueue={()=>setTab("cancellations")} />},
          {
            key: "shops",
            label: "Shop moderation",
            children: pages(shops, null, [
              {
                title: "Shop",
                dataIndex: "name",
                render: (v, s) => <a href={`#/shop/${s.slug}`}>{v}</a>,
              },
              {
                title: "Availability",
                render: (_, s) => (
                  <Status
                    value={
                      s.isSuspended
                        ? "SUSPENDED"
                        : s.isActive
                          ? "ACTIVE"
                          : "PAUSED"
                    }
                  />
                ),
              },
              {
                title: "Action",
                render: (_, s) => (
                  <Button onClick={() => setTarget(s)}>
                    {s.isSuspended ? "Restore shop" : "Suspend shop"}
                  </Button>
                ),
              },
            ]),
          },
          {
            key: "accounts",
            label: "Accounts",
            children: pages(accounts, "accounts", [
              { title: "Member", dataIndex: "displayName" },
              { title: "Username", dataIndex: "username" },
              { title: "Role", dataIndex: "role" },
              {
                title: "Status",
                render: (_, a) => (
                  <Status value={a.isActive ? "ACTIVE" : "INACTIVE"} />
                ),
              },
            ]),
          },
          {
            key: "sellers",
            label: "Seller applications",
            children: pages(queue, "items", [
              { title: "Application", dataIndex: "id" },
              { title: "Version", dataIndex: "submissionVersion" },
              {
                title: "Status",
                dataIndex: "status",
                render: (v) => <Status value={v} />,
              },
              { title: "Updated", dataIndex: "updatedAt", render: date },
              {
                title: "Action",
                render: (_, a) => (
                  <Button
                    loading={busy}
                    onClick={async () => {
                      setBusy(true);
                      setError();
                      try {
                        setReview(await api.applicationDetails(a.id));
                      } catch (e) {
                        setError(e);
                      } finally {
                        setBusy(false);
                      }
                    }}
                  >
                    Review
                  </Button>
                ),
              },
            ]),
          },
          {
            key: "cancellations",
            label: "Cancellation queue",
            children: <><Button className="feedback" loading={cases.loading} onClick={cases.reload}>Refresh cancellation queue</Button>{pages(cases, "items", [
              { title: "Order", dataIndex: "orderId" },
              { title: "Reason", dataIndex: "reason" },
              {
                title: "Status",
                dataIndex: "status",
                render: (v) => <Status value={v} />,
              },
              { title: "Updated", dataIndex: "updatedAt", render: date },
              { title: "Action", render:(_,value)=><Button onClick={()=>{setCancellation(value);setError();}}>Review request</Button> },
            ])}</>,
          },
        ]}
      />
      <Modal open={!!cancellation} title={`Cancellation request #${cancellation?.id || ""}`} onCancel={()=>setCancellation(null)} footer={null} destroyOnHidden>
        <Feedback error={error} />
        {cancellation && <><p>Order {cancellation.orderId} · <Status value={cancellation.status} /></p><p>{cancellation.reason}</p><p>{cancellation.message}</p>
        <p className="muted">Reviewing this request does not cancel the order or refund a payment.</p>
        <Form key={`${cancellation.id}:${cancellation.revision}`} autoComplete="off" layout="vertical" onFinish={async values=>{
          setBusy(true);setError();try {
            const result=await api.reviewCancellation({...values,id:cancellation.id,expectedRevision:cancellation.revision,clientReference:crypto.randomUUID()});
            setCancellation(result.request);cases.reload();
          } catch(e){setError(e);}finally{setBusy(false);}
        }}>
          <Form.Item name="status" label="Review decision" rules={[{required:true}]}><Select options={[{value:"IN_REVIEW",label:"Start review"},{value:"REJECTED",label:"Reject request"},{value:"AWAITING_NATIVE_CANCELLATION",label:"Approve for cancellation processing"}]} /></Form.Item>
          <Form.Item name="message" label="Message about this decision" rules={[{required:true,whitespace:true}]}><Input.TextArea autoComplete="off" /></Form.Item>
          <Button htmlType="submit" type="primary" loading={busy} disabled={["COMPLETED","WITHDRAWN","REJECTED"].includes(cancellation.status)}>Save review</Button>
        </Form></>}
      </Modal>
      <Modal
        open={!!target}
        title={target?.isSuspended ? "Restore shop" : "Suspend shop"}
        onCancel={() => setTarget(null)}
        footer={null}
        destroyOnHidden
      >
        <Feedback error={error} />
        <p>{target?.name}</p>
        <Form
          autoComplete="off"
          layout="vertical"
          onFinish={async (v) => {
            setBusy(true);
            setError();
            try {
              await api.moderateStore({
                storeId: target.id,
                suspended: !target.isSuspended,
                expectedRevision: target.statusRevision,
                reason: v.reason,
                clientReference: crypto.randomUUID(),
              });
              setTarget(null);
              shops.reload();
            } catch (e) {
              setError(e);
            } finally {
              setBusy(false);
            }
          }}
        >
          <Form.Item
            name="reason"
            label="Reason for this decision"
            rules={[{ required: true }]}
          >
            <Input.TextArea autoComplete="off" rows={4} />
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={busy}>
            Confirm decision
          </Button>
        </Form>
      </Modal>
      <Modal
        title="Review seller application"
        open={!!review}
        onCancel={() => setReview(null)}
        footer={null}
        destroyOnHidden
      >
        <Feedback error={error} />
        {review && (
          <>
            <h3>{review.storeName}</h3>
            <p>
              {review.legalName} · {review.country}
            </p>
            <p>{review.description}</p>
            <p>Registration: {review.businessRegistration || "Not provided"}</p>
            <p>
              Evidence reference: {review.evidenceReference || "Not provided"}
            </p>
            <Form
              autoComplete="off"
              layout="vertical"
              onFinish={async (v) => {
                setBusy(true);
                setError();
                try {
                  await api.reviewApplication({
                    id: review.id,
                    expectedRevision: review.revision,
                    clientReference: crypto.randomUUID(),
                    ...v,
                  });
                  setReview(null);
                  queue.reload();
                } catch (e) {
                  setError(e);
                } finally {
                  setBusy(false);
                }
              }}
            >
              <Form.Item
                name="decision"
                label="Decision"
                rules={[{ required: true }]}
              >
                <Select
                  options={[
                    { value: "APPROVED", label: "Approve" },
                    { value: "REJECTED", label: "Reject" },
                  ]}
                />
              </Form.Item>
              <Form.Item
                name="reason"
                label="Reason"
                rules={[{ required: true }]}
              >
                <Input.TextArea autoComplete="off" />
              </Form.Item>
              <Button type="primary" htmlType="submit" loading={busy}>
                Confirm decision
              </Button>
            </Form>
          </>
        )}
      </Modal>
    </section>
  );
}
