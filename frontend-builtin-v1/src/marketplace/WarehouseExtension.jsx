// Copyright (C) 2026 cxtra contributors. SPDX-License-Identifier: AGPL-3.0-only
import React, { useState } from "react";
import { Button, Checkbox, Form, InputNumber, Modal } from "antd";
import { call } from "../api/marketplace/request";
import { Feedback } from "./shared";
/** Exact decimal multiplication for the displayed contractual daily fee, without floating-point rounding. */
export function extensionFee(rate, days) {
  const text = String(rate);
  if (!/^\d+(\.\d+)?$/.test(text) || !Number.isSafeInteger(days) || days < 1)
    throw Error("Invalid storage rate or duration.");
  const [whole, fraction = ""] = text.split(".");
  const units = BigInt(whole + fraction) * BigInt(days);
  if (!fraction.length) return String(units);
  const value = String(units).padStart(fraction.length + 1, "0");
  return value.slice(0, -fraction.length) + "." + value.slice(-fraction.length);
}
export default function WarehouseExtension({ holding, reload }) {
  const [open, setOpen] = useState(false),
    [days, setDays] = useState(1),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(),
    [reference, setReference] = useState();
  if (holding.status !== "STORED") return null;
  const fee = extensionFee(holding.contract.dailyFee, days);
  return (
    <>
      <Button
        className="feedback"
        onClick={() => {
          setReference(crypto.randomUUID());
          setOpen(true);
        }}
      >
        Request storage extension
      </Button>
      <Modal
        open={open}
        title="Extend storage agreement"
        footer={null}
        onCancel={() => setOpen(false)}
        destroyOnHidden
      >
        <Feedback error={error} />
        <p>
          Daily rate: {holding.contract.dailyFee} {holding.currency}. The
          extension takes effect after operator approval; no payment is
          collected by this request.
        </p>
        <Form
          autoComplete="off"
          layout="vertical"
          onFinish={async () => {
            setBusy(true);
            setError();
            try {
              await call("requestMyStorageExtension", {
                id: holding.id,
                expectedRevision: holding.revision,
                days,
                acceptedFee: fee,
                operationsConfirmed: true,
                clientReference: reference,
              });
              setOpen(false);
              reload();
            } catch (e) {
              setError(e);
            } finally {
              setBusy(false);
            }
          }}
        >
          <Form.Item label="Additional days">
            <InputNumber
              autoComplete="off"
              min={1}
              max={holding.contract.maxExtensionDays}
              value={days}
              onChange={(v) =>
                setDays(Number.isSafeInteger(v) && v > 0 ? v : 1)
              }
            />
          </Form.Item>
          <p>
            Additional agreed fee:{" "}
            <strong>
              {fee} {holding.currency}
            </strong>
          </p>
          <Form.Item
            name="confirmed"
            valuePropName="checked"
            rules={[
              {
                validator: (_, v) =>
                  v
                    ? Promise.resolve()
                    : Promise.reject(
                        Error("Agree to the additional fee and period."),
                      ),
              },
            ]}
          >
            <Checkbox>I agree to this additional period and fee.</Checkbox>
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={busy}>
            Request approval
          </Button>
        </Form>
      </Modal>
    </>
  );
}
