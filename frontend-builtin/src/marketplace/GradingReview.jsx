// Copyright (C) 2026 cxtra contributors. SPDX-License-Identifier: AGPL-3.0-only
import React, { useState } from "react";
import {
  Button,
  Card,
  Checkbox,
  Form,
  Input,
  Modal,
  Select,
  Table,
} from "antd";
import { call } from "../api/marketplace/request";
import { Resource, Feedback, Status, useResource } from "./shared";
/** Owner review binds the latest source version and requires explicit human confirmation. */
function receiptCards(receipt) {
  try {
    const payload =
      typeof receipt.payload === "string"
        ? JSON.parse(receipt.payload)
        : receipt.payload;
    return Array.isArray(payload?.cards) ? payload.cards : [];
  } catch {
    return [];
  }
}
export default function GradingReview({ submission, results, reload }) {
  const receipts = useResource(
    () => call("myGradingReceiptHistory", { id: submission.id, first: 1 }),
    [submission.id, submission.revision],
  );
  const [target, setTarget] = useState(),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(),
    [reference, setReference] = useState();
  async function save(v) {
    setBusy(true);
    setError();
    try {
      if (target.kind === "receipt")
        await call("decideMyGradingReceipt", {
          id: submission.id,
          receiptId: target.row.id,
          expectedRevision: submission.revision,
          decision: v.decision,
          message: v.message,
        });
      else
        await call("decideMyGradingResult", {
          submissionId: submission.id,
          resultId: target.row.id,
          expectedRevision: submission.revision,
          decision: v.decision,
          requestedAction:
            v.decision === "CONFIRM" ? v.requestedAction : undefined,
          message: v.message,
          resultReviewed: true,
          clientReference: reference,
        });
      setTarget();
      reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  function open(kind, row) {
    setReference(crypto.randomUUID());
    setTarget({ kind, row });
  }
  return (
    <>
      <h3>Review and next steps</h3>
      <Feedback error={error} />
      {submission.canCancel && (
        <Button
          disabled={busy}
          onClick={() =>
            Modal.confirm({
              title: "Cancel this grading registration?",
              content: "This does not record a refund or physical return.",
              onOk: async () => {
                setBusy(true);
                try {
                  await call("cancelMyGradingSubmission", {
                    id: submission.id,
                    expectedRevision: submission.revision,
                  });
                  reload();
                } catch (e) {
                  setError(e);
                  throw e;
                } finally {
                  setBusy(false);
                }
              },
            })
          }
        >
          Cancel registration
        </Button>
      )}
      <Resource resource={receipts}>
        {(page) =>
          page.items.map((receipt) => (
            <Card
              className="feedback"
              key={receipt.id}
              title="Latest intake record"
            >
              <Table
                rowKey="reference"
                pagination={false}
                dataSource={receiptCards(receipt)}
                columns={[
                  { title: "Received card", dataIndex: "name" },
                  { title: "Reference", dataIndex: "reference" },
                  { title: "Condition", dataIndex: "condition" },
                  {
                    title: "Identity matches",
                    dataIndex: "identity_matches",
                    render: (v) => (v ? "Yes" : "No"),
                  },
                ]}
              />
              <p>
                Unresolved observations: {receipt.unresolvedIssues?.length || 0}
              </p>
              {receipt.images?.map((i) => (
                <a key={i.id} href={i.url} target="_blank" rel="noreferrer">
                  View {i.kind.toLowerCase()} image · {i.cardReference}{" "}
                </a>
              ))}
              {["RECEIPT_REVIEW", "RECEIPT_DISPUTED"].includes(
                submission.status,
              ) && (
                <Button onClick={() => open("receipt", receipt)}>
                  Review actual intake
                </Button>
              )}
            </Card>
          ))
        }
      </Resource>
      {results
        .filter((r) => r.isLatest && !r.isDemo && !r.ownerDecision)
        .map((r) => (
          <Button
            className="feedback"
            key={r.id}
            onClick={() => open("result", r)}
          >
            Review result version {r.version}
          </Button>
        ))}
      <Modal
        open={!!target}
        title={
          target?.kind === "receipt" ? "Review intake" : "Review grading result"
        }
        onCancel={() => setTarget()}
        footer={null}
        destroyOnHidden
      >
        <Feedback error={error} />
        <p>
          Confirm only after checking the complete card record. Dispute any
          discrepancy. A next-step choice records your intention; it does not
          execute transport, storage or listing.
        </p>
        <Form layout="vertical" autoComplete="off" onFinish={save}>
          <Form.Item
            name="decision"
            label="Your decision"
            rules={[{ required: true }]}
          >
            <Select
              options={[
                { value: "CONFIRM", label: "Confirm after review" },
                { value: "DISPUTE", label: "Dispute discrepancy" },
              ]}
            />
          </Form.Item>
          {target?.kind === "result" && (
            <Form.Item
              noStyle
              shouldUpdate={(a, b) => a.decision !== b.decision}
            >
              {({ getFieldValue }) =>
                getFieldValue("decision") === "CONFIRM" && (
                  <Form.Item
                    name="requestedAction"
                    label="Requested next step"
                    rules={[{ required: true }]}
                  >
                    <Select
                      options={[
                        { value: "HOLD", label: "Request storage" },
                        {
                          value: "RETURN_DOMESTIC",
                          label: "Return to my address",
                        },
                        {
                          value: "LIST_FOR_SALE",
                          label: "Request listing for sale",
                        },
                      ]}
                    />
                  </Form.Item>
                )
              }
            </Form.Item>
          )}
          <Form.Item
            name="message"
            label="Review notes (required for disputes)"
          >
            <Input.TextArea autoComplete="off" rows={4} />
          </Form.Item>
          <Form.Item
            name="confirmed"
            valuePropName="checked"
            rules={[
              {
                validator: (_, v) =>
                  v
                    ? Promise.resolve()
                    : Promise.reject(
                        Error("Review and confirm the actual card record."),
                      ),
              },
            ]}
          >
            <Checkbox>
              I reviewed the latest card record and confirm this decision.
            </Checkbox>
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={busy}>
            Save my decision
          </Button>
        </Form>
      </Modal>
    </>
  );
}
