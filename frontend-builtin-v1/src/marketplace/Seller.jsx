// Copyright (C) 2026 cxtra contributors.
import { SellerOrders } from "./SellerOrders";
import { SellerDeliverySettings } from "./SellerDelivery";
import MaterialIcon from "../MaterialIcon";
// SPDX-License-Identifier: AGPL-3.0-only
import React, { useState, useEffect } from "react";
import {
  Alert,
  Badge,
  Button,
  Card,
  Checkbox,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Table,
  Tabs,
} from "antd";
import { call } from "../api/marketplace/request";
import * as api from "../api/marketplace/seller";
import {
  useResource,
  Resource,
  Feedback,
  SectionTitle,
  Status,
  navigate,
} from "./shared";
export function Seller() {
  const [tab, setTab] = useState("orders");
  const [cursor, setCursor] = useState();
  const carriers = useResource(() => call("officialDeliveryCarriers"));
  const shop = useResource(api.myShop);
  const products = useResource(() => api.inventory(cursor), [cursor]);
  const summary = useResource(api.sellerOrderSummary);
  useEffect(() => {
    const refresh = () => {if (document.visibilityState !== "hidden" && !summary.loading) summary.reload();};
    const timer = setInterval(refresh, 30000);
    window.addEventListener("focus", refresh);
    return () => {clearInterval(timer); window.removeEventListener("focus", refresh);};
  }, [summary.loading, summary.reload]);
  const types = useResource(api.productTypes);
  const [editing, setEditing] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState();
  const [success, setSuccess] = useState("");
  async function action(work) {
    setBusy(true);
    setError();
    setSuccess("");
    try {
      await work();
      setSuccess("Saved successfully.");
      setEditing(null);
      products.reload();
      summary.reload();
      shop.reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="market-section">
      <SectionTitle
        eyebrow="SELLER STUDIO"
        title={shop.data?.name || "Your shop"}
      >
        <Button type="primary" onClick={() => setEditing({})}>
          List an item
        </Button>
      </SectionTitle>
      <div className="service-links">
        <a href="#/seller/auctions">Auctions</a>
        <a href="#/notifications">Shop news & notifications</a>
        <a href="#/buying">Customer requests</a>
      </div>
      <Feedback error={error} success={success} />
      <div className="seller-overview">
        <Card>
          <span>Shop status</span>
          <h3>
            {shop.data?.isActive ? "Open for business" : "Paused / unavailable"}
          </h3>
        </Card>
        <Card>
          <span>Inventory on this page</span>
          <h3>
            {products.loading ? "—" : (products.data?.length ?? "—")} listings
          </h3>
        </Card>
        <Card>
          <span>Orders awaiting confirmation</span>
          <h3>{summary.data?.new ?? "—"}</h3>
          <Button icon={<MaterialIcon name="receipt_long" />} onClick={() => setTab("orders")}>Open order inbox</Button>
        </Card>
      </div>
      <Tabs
        activeKey={tab}
        onChange={(v) => {
          setTab(v);
          setCursor();
        }}
        items={[
          {
            key: "products",
            label: "Inventory",
            children: (
              <Resource resource={products}>
                {(items) => (
                  <>
                    <Table
                      rowKey="id"
                      pagination={false}
                      dataSource={items}
                      columns={[
                        { title: "Product", dataIndex: "name" },
                        { title: "SKU", dataIndex: "sku" },
                        {
                          title: "Price",
                          dataIndex: "desiredPrice",
                          render: (v, p) => `${v} ${p.expectedCurrency || ""}`,
                        },
                        {
                          title: "Sync",
                          dataIndex: "syncStatus",
                          render: (v) => <Status value={v} />,
                        },
                        {
                          title: "Actions",
                          render: (_, p) => (
                            <>
                              <Button disabled={p.syncStatus === "IMPORTING"} onClick={() => setEditing(p)}>
                                Edit
                              </Button>
                              <Button
                                disabled={busy || p.syncStatus === "IMPORTING"}
                                onClick={() =>
                                  action(() =>
                                    api.syncProduct({
                                      id: p.id,
                                      expectedRevision: p.revision,
                                    }),
                                  )
                                }
                              >
                                Publish / sync
                              </Button>
                            </>
                          ),
                        },
                      ]}
                    />
                    <div className="pagination">
                      {cursor && (
                        <Button onClick={() => setCursor()}>First page</Button>
                      )}
                      {items.length === 30 && (
                        <Button onClick={() => setCursor(items.at(-1).id)}>
                          More inventory
                        </Button>
                      )}
                    </div>
                  </>
                )}
              </Resource>
            ),
          },
          {
            key: "orders",
            label: <span>Orders to fulfill <Badge count={summary.data?.new || 0} /></span>,
            children: <SellerOrders active={tab === "orders"} summary={summary} carriers={carriers.data || []} />,
          },
          {
            key: "delivery",
            label: "Delivery options",
            children: <SellerDeliverySettings />,
          },
          {
            key: "shop",
            label: "Shop settings",
            children: (
              <Resource resource={shop}>
                {(s) => (
                  <Card title="Shop profile">
                    <Form
                      autoComplete="off"
                      key={s.updatedAt}
                      layout="vertical"
                      initialValues={s}
                      onFinish={(v) => action(() => api.saveShop(v))}
                    >
                      {[
                        "name",
                        "description",
                        "shippingPolicy",
                        "returnPolicy",
                        "country",
                      ].map((name) => (
                        <Form.Item
                          key={name}
                          name={name}
                          label={name.replace(/([A-Z])/g, " $1")}
                        >
                          <Input autoComplete="off" />
                        </Form.Item>
                      ))}
                      <Button type="primary" htmlType="submit" loading={busy}>
                        Save shop profile
                      </Button>
                    </Form>
                    <Button
                      className="feedback"
                      loading={busy}
                      onClick={() =>
                        action(() =>
                          api.changeAvailability({
                            active: !s.isActive,
                            expectedRevision: s.statusRevision,
                            clientReference: crypto.randomUUID(),
                          }),
                        )
                      }
                    >
                      {s.isActive ? "Pause shop" : "Reopen shop"}
                    </Button>
                    <a href={`#/shop/${s.slug}`}>
                      View public shop <MaterialIcon name="search" />
                    </a>
                  </Card>
                )}
              </Resource>
            ),
          },
        ]}
      />
      <Modal
        title={editing?.id ? "Edit listing" : "Create a listing"}
        open={!!editing}
        onCancel={() => setEditing(null)}
        footer={null}
        destroyOnHidden
      >
        <Feedback error={error} />
        <Form
          autoComplete="off"
          key={editing?.id || "new"}
          layout="vertical"
          initialValues={{
            ...editing,
            price: editing?.desiredPrice,
            desiredPublished: editing?.desiredPublished ?? false,
          }}
          onFinish={(v) =>
            action(() =>
              api.saveProduct({
                id: editing.id,
                expectedRevision: editing.revision,
                input: v,
              }),
            )
          }
        >
          <Form.Item name="name" label="Item name" rules={[{ required: true }]}>
            <Input autoComplete="off" />
          </Form.Item>
          <Form.Item name="lowStockThreshold" label="Low stock threshold" extra="Leave empty to use the platform default." rules={[{type:"number",min:1,max:1000000}]}><InputNumber min={1} max={1000000} precision={0} style={{width:"100%"}} /></Form.Item>
          <Form.Item name="description" label="Description">
            <Input.TextArea autoComplete="off" rows={3} />
          </Form.Item>
          <div className="form-row">
            <Form.Item name="sku" label="SKU" rules={[{ required: true }]}>
              <Input autoComplete="off" />
            </Form.Item>
            <Form.Item
              name="price"
              label="Price (shop currency)"
              rules={[{ required: true }]}
            >
              <Input autoComplete="off" inputMode="decimal" />
            </Form.Item>
          </div>
          <Form.Item
            name="productTypeId"
            label="Product type"
            rules={editing?.id ? [] : [{ required: true }]}
          >
            <Select
              options={(types.data || []).map((t) => ({
                value: t.id,
                label: t.name,
              }))}
            />
          </Form.Item>
          <Form.Item name="desiredPublished" valuePropName="checked">
            <Checkbox>Request public availability when synchronized</Checkbox>
          </Form.Item>
          <p className="muted">
            Saving creates a local listing. Publish / sync submits it through
            the normal approval and inventory rules.
          </p>
          <Button type="primary" htmlType="submit" loading={busy}>
            Save listing
          </Button>
        </Form>
      </Modal>

    </section>
  );
}
export function SellerApplication() {
  const r = useResource(api.myApplication);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState();
  const [success, setSuccess] = useState("");
  return (
    <section className="market-section">
      <SectionTitle
        eyebrow="SHARE WHAT YOU COLLECT"
        title="Open your shop"
      />
      <p className="muted">
        Tell us about your shop. Applications are reviewed before seller access
        is granted.
      </p>
      <Feedback error={error} success={success} />
      {r.loading ? (
        <p>Loading application…</p>
      ) : r.error ? (
        <Feedback error={r.error} />
      ) : (
        <Card
          style={{ maxWidth: 700 }}
          title={r.data ? "Your seller application" : "Your shop details"}
        >
          {r.data && (
            <>
              <Status value={r.data.status} />
              <p>{r.data.decisionReason}</p>
            </>
          )}
          <Form
            autoComplete="off"
            key={r.data?.revision || 0}
            layout="vertical"
            initialValues={r.data || { country: "VN" }}
            onFinish={async (input) => {
              setBusy(true);
              setError();
              try {
                await api.applyToSell({
                  input,
                  expectedRevision: r.data?.revision || 0,
                  clientReference: crypto.randomUUID(),
                });
                setSuccess("Application submitted for review.");
                r.reload();
              } catch (e) {
                setError(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            {[
              ["storeName", "Shop name"],
              ["legalName", "Legal name"],
              ["businessRegistration", "Business registration (if applicable)"],
              ["country", "Country code"],
              ["description", "About your shop"],
              ["evidenceReference", "Evidence reference (if required)"],
            ].map(([name, label]) => (
              <Form.Item
                name={name}
                label={label}
                key={name}
                rules={
                  ["storeName", "legalName"].includes(name)
                    ? [{ required: true }]
                    : []
                }
              >
                <Input autoComplete="off" />
              </Form.Item>
            ))}
            <Button
              type="primary"
              htmlType="submit"
              loading={busy}
              disabled={["PENDING", "APPROVED"].includes(r.data?.status)}
            >
              Submit application
            </Button>
          </Form>
        </Card>
      )}
    </section>
  );
}
