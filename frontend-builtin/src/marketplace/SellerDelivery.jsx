// SPDX-License-Identifier: AGPL-3.0-only
import React, { useState } from "react";
import { Alert, Button, Card, Form, Input, Select, Switch } from "antd";
import { call } from "../api/marketplace/request";
import { Resource, Feedback, useResource } from "./shared";
export function SellerDeliverySettings() {
  const r = useResource(() => call("myStoreDeliveryOptions"));
  const carriers = useResource(() => call("officialDeliveryCarriers"));
  const [editing, setEditing] = useState(),
    [error, setError] = useState(),
    [busy, setBusy] = useState(false),
    [form] = Form.useForm();
  return (
    <Resource resource={r}>
      {(data) =>
        !data.enabled ? null : (
          <>
            <Alert
              type="info"
              message="Publish delivery arrangements before customers check out"
              description="Carrier charges are paid directly by the recipient or seller, outside the native checkout amount. Official tracking references are added when handing over an actual order."
            />
            <Feedback error={error} />
            <div className="services-grid feedback">
              {data.items.map((o) => (
                <Card key={o.id} title={o.name}>
                  <p>
                    {o.carrier.name} · {o.fee_notice}
                  </p>
                  <p>{o.instructions}</p>
                  <Button
                    onClick={() => {
                      setEditing(o);
                      form.setFieldsValue({
                        code: o.code,
                        name: o.name,
                        carrierCode: o.carrier_code,
                        feePayer: o.fee_payer,
                        instructions: o.instructions,
                        active: o.active,
                      });
                    }}
                  >
                    Edit delivery option
                  </Button>
                </Card>
              ))}
            </div>
            <Button
              onClick={() => {
                setEditing();
                form.resetFields();
              }}
            >
              New delivery option
            </Button>
            <Form
              form={form}
              autoComplete="off"
              layout="vertical"
              initialValues={{ active: true, feePayer: "RECIPIENT" }}
              onFinish={async (values) => {
                setBusy(true);
                setError();
                try {
                  const { code, ...input } = values;
                  await call("saveMyDeliveryOption", {
                    code,
                    expectedRevision: editing?.revision || 0,
                    input,
                  });
                  setEditing();
                  form.resetFields();
                  r.reload();
                } catch (e) {
                  setError(e);
                } finally {
                  setBusy(false);
                }
              }}
            >
              <Form.Item
                name="code"
                label="Delivery option code"
                rules={[
                  { required: true, pattern: /^[a-z0-9][a-z0-9-]{0,63}$/ },
                ]}
              >
                <Input autoComplete="off" disabled={!!editing} />
              </Form.Item>
              <Form.Item
                name="name"
                label="Delivery option name"
                rules={[{ required: true, max: 150 }]}
              >
                <Input autoComplete="off" />
              </Form.Item>
              <Form.Item
                name="carrierCode"
                label="Official carrier"
                rules={[{ required: true }]}
              >
                <Select
                  options={carriers.data?.map((c) => ({
                    value: c.code,
                    label: c.name,
                  }))}
                />
              </Form.Item>
              <Form.Item
                name="feePayer"
                label="Who pays the carrier directly?"
                rules={[{ required: true }]}
              >
                <Select
                  options={[
                    {
                      value: "RECIPIENT",
                      label: "Customer / recipient pays the carrier",
                    },
                    { value: "SELLER", label: "Seller pays the carrier" },
                  ]}
                />
              </Form.Item>
              <Form.Item
                name="instructions"
                label="Published delivery instructions"
                rules={[{ required: true, max: 2000 }]}
              >
                <Input.TextArea autoComplete="off" rows={4} />
              </Form.Item>
              <Form.Item
                name="active"
                label="Available to customers"
                valuePropName="checked"
              >
                <Switch />
              </Form.Item>
              <Button htmlType="submit" type="primary" loading={busy}>
                Save delivery option
              </Button>
            </Form>
          </>
        )
      }
    </Resource>
  );
}
export function CheckoutSellerDelivery({ data, disabled, onSelect }) {
  if (!data?.enabled) return null;
  return (
    <div className="seller-delivery-choices">
      <Alert
        type="info"
        message="Seller-published carrier arrangements"
        description="These arrangements are separate from the platform checkout delivery method. Carrier fees paid on delivery are not included in the displayed checkout total."
      />
      {data.groups.map((g) => (
        <Card
          key={g.store_id}
          title={g.store_name}
          type="inner"
          className="feedback"
        >
          {g.options.length ? (
            <>
              <Select
                aria-label={`Delivery arrangement for ${g.store_name}`}
                disabled={disabled}
                style={{ width: "100%" }}
                placeholder="Choose a seller-published option"
                value={g.selected_id || undefined}
                options={g.options.map((o) => ({ value: o.id, label: o.name }))}
                onChange={(id) => {
                  const option = g.options.find((o) => o.id === id);
                  onSelect(option);
                }}
              />
              {g.options
                .filter((o) => o.id === g.selected_id)
                .map((o) => (
                  <div key={o.id}>
                    <p>{o.instructions}</p>
                    <strong>{o.fee_notice}</strong>
                    <p>
                      <a
                        href={o.carrier.tracking_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Official {o.carrier.name} tracking
                      </a>
                    </p>
                  </div>
                ))}
            </>
          ) : (
            <Alert
              type="warning"
              message="This seller has not published an available delivery option. Contact the shop before ordering."
            />
          )}
        </Card>
      ))}
    </div>
  );
}
