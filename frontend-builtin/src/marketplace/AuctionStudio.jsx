// Copyright (C) 2026 cxtra contributors. SPDX-License-Identifier: AGPL-3.0-only
import React, { useState } from "react";
import {
  Alert,
  DatePicker,
  Button,
  Card,
  Checkbox,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
} from "antd";
import { call } from "../api/marketplace/request";
import { inventory } from "../api/marketplace/seller";
import {
  Resource,
  Feedback,
  SectionTitle,
  Status,
  statusText,
  useResource,
} from "./shared";
import { PageButtons } from "./Services";
/** Create a private configuration, then explicitly submit and consent to publication. */
export default function AuctionStudio() {
  const [cursor, setCursor] = useState(),
    [open, setOpen] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(),
    [reference, setReference] = useState(),
    [productCursor, setProductCursor] = useState();
  const r = useResource(
    () => call("myAuctionPlans", { beforeId: cursor }),
    [cursor],
  );
  const products = useResource(() => inventory(productCursor), [productCursor]);
  async function act(work) {
    setBusy(true);
    setError();
    try {
      await work();
      r.reload();
      return true;
    } catch (e) {
      setError(e);
      return false;
    } finally {
      setBusy(false);
    }
  }
  async function transition(p, op) {
    const nonce = crypto.randomUUID();
    Modal.confirm({
      title:
        op === "submitMyAuctionPlan"
          ? "Submit this plan for review?"
          : "Publish this approved preview?",
      content:
        op === "submitMyAuctionPlan"
          ? "This submits configuration for operator approval."
          : "The approved title, product and terms will be public. This does not enable live bidding.",
      onOk: async () => {
        if (
          !(await act(() =>
            call(op, {
              ...(op === "submitMyAuctionPlan"
                ? { id: p.id, expectedRevision: p.revision }
                : {
                    planId: p.id,
                    expectedPlanRevision: p.revision,
                    publicAccepted: true,
                  }),
              clientReference: nonce,
              operationsConfirmed: true,
            }),
          ))
        )
          throw Error("Action was not completed.");
      },
    });
  }
  return (
    <section className="market-section">
      <SectionTitle eyebrow="SELLER STUDIO" title="Your auction plans">
        <Button
          type="primary"
          onClick={() => {
            setReference(crypto.randomUUID());
            setOpen(true);
          }}
        >
          Create an auction plan
        </Button>
      </SectionTitle>
      <a href="#/seller">Back to seller studio</a>
      <Alert
        className="feedback"
        type="info"
        message="Plans are private configuration. Approval and publication create a preview; they do not reserve stock or enable bidding."
      />
      <Feedback error={error} />
      <Resource resource={r}>
        {(page) => (
          <>
            <div className="services-grid">
              {page.items.map((p) => (
                <Card
                  key={p.id}
                  title={p.title}
                  extra={<Status value={p.status} />}
                >
                  <p>{p.productName}</p>
                  <p>
                    {p.configuration.startingPrice} {p.currency}
                  </p>
                  <p>{p.configuration.participationTerms}</p>
                  {["DRAFT", "NEEDS_INFO"].includes(p.status) && (
                    <Button
                      loading={busy}
                      onClick={() => transition(p, "submitMyAuctionPlan")}
                    >
                      Submit for review
                    </Button>
                  )}
                  {p.status === "APPROVED" && !p.publiclyListed && (
                    <Button
                      loading={busy}
                      onClick={() => transition(p, "publishMyAuctionPreview")}
                    >
                      Consent and publish preview
                    </Button>
                  )}
                  {p.publiclyListed && (
                    <a href={`#/auction-preview/${p.previewReference}`}>
                      View published preview
                    </a>
                  )}
                </Card>
              ))}
            </div>
            <PageButtons {...{ page, cursor, setCursor }} />
          </>
        )}
      </Resource>
      <Modal
        title="Configure auction proposal"
        open={open}
        footer={null}
        onCancel={() => setOpen(false)}
        destroyOnHidden
        width={720}
      >
        <Feedback error={error} />
        <Form
          autoComplete="off"
          layout="vertical"
          initialValues={{
            currency: "VND",
            buyerFee: "0",
            depositMinimum: "0",
            depositPercent: "0",
            settlementMode: "FULL_COVERAGE",
            maxBids: 0,
            paymentHours: 24,
          }}
          onFinish={async (v) => {
            const { productId, confirmed, ...input } = v;
            input.startsAt = new Date(input.startsAt).toISOString();
            input.endsAt = new Date(input.endsAt).toISOString();
            if (
              await act(() =>
                call("createMyAuctionPlan", {
                  productId,
                  input,
                  clientReference: reference,
                  operationsConfirmed: true,
                }),
              )
            )
              setOpen(false);
          }}
        >
          <Form.Item
            name="productId"
            label="Your managed product"
            rules={[{ required: true }]}
          >
            <Select
              loading={products.loading}
              options={products.data?.map((p) => ({
                value: p.id,
                label: p.name,
              }))}
            />
          </Form.Item>
          <Feedback error={products.error} />
          <div className="pagination">
            {productCursor && (
              <Button onClick={() => setProductCursor()}>
                First product page
              </Button>
            )}
            {products.data?.length === 30 && (
              <Button onClick={() => setProductCursor(products.data.at(-1).id)}>
                More products
              </Button>
            )}
          </div>
          {[
            "title",
            "participationTerms",
            "feeNotice",
            "cancellationRules",
            "withdrawalRules",
            "compensationRules",
            "scoRules",
            "currency",
            "startingPrice",
            "bidIncrement",
            "buyerFee",
            "depositMinimum",
            "depositPercent",
          ].map((name) => (
            <Form.Item
              key={name}
              name={name}
              label={name.replace(/([A-Z])/g, " $1")}
              rules={[{ required: true }]}
            >
              <Input autoComplete="off" />
            </Form.Item>
          ))}
          <Form.Item
            name="settlementMode"
            label="Proposed settlement mode"
            rules={[{ required: true }]}
          >
            <Select
              options={["FULL_COVERAGE", "POSTPAID_DEPOSIT"].map((value) => ({
                value,
                label: statusText(value),
              }))}
            />
          </Form.Item>
          {["maxBids", "paymentHours"].map((name) => (
            <Form.Item
              key={name}
              name={name}
              label={name.replace(/([A-Z])/g, " $1")}
              rules={[{ required: true }]}
            >
              <InputNumber
                autoComplete="off"
                min={name === "paymentHours" ? 1 : 0}
              />
            </Form.Item>
          ))}
          {["startsAt", "endsAt"].map((name) => (
            <Form.Item
              key={name}
              name={name}
              label={
                name === "startsAt"
                  ? "Starts (your local time)"
                  : "Ends (your local time)"
              }
              rules={[{ required: true }]}
            >
              <DatePicker showTime style={{ width: "100%" }} />
            </Form.Item>
          ))}
          <Form.Item
            name="confirmed"
            valuePropName="checked"
            rules={[
              {
                validator: (_, v) =>
                  v
                    ? Promise.resolve()
                    : Promise.reject(Error("Confirm these proposed terms.")),
              },
            ]}
          >
            <Checkbox>
              I reviewed this configuration and own the selected product.
            </Checkbox>
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={busy}>
            Save private plan
          </Button>
        </Form>
      </Modal>
    </section>
  );
}
