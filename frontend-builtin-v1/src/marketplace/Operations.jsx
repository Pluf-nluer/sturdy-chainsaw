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
  Modal,
  Select,
  Table,
  Tabs,
} from "antd";
import { call } from "../api/marketplace/request";
import {
  Resource,
  Feedback,
  SectionTitle,
  Status,
  date,
  statusText,
  useResource,
} from "./shared";
import { PageButtons } from "./Services";
const queues = {
  grading: {
    label: "Grading applications",
    query: "adminGradingSubmissions",
    detail: "adminGradingSubmission",
  },
  storage: {
    label: "Warehouse custody",
    query: "adminStorageHoldings",
    detail: "adminStorageHolding",
  },
  auctions: {
    label: "Auction plans",
    query: "adminAuctionPlans",
    detail: "adminAuctionPlan",
  },
  support: {
    label: "Grading support",
    query: "adminGradingCases",
    detail: "adminGradingCase",
  },
};
/** Official operator actions require the existing dedicated server permissions and attestations. */
export default function Operations() {
  const [tab, setTab] = useState("grading"),
    [cursor, setCursor] = useState(),
    [selected, setSelected] = useState(),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(),
    [reference, setReference] = useState();
  const q = queues[tab];
  const r = useResource(
    () => call(q.query, { beforeId: cursor }),
    [tab, cursor],
  );
  async function inspect(row) {
    setBusy(true);
    setError();
    try {
      setSelected(await call(q.detail, { id: row.id }));
      setReference(crypto.randomUUID());
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  async function save(v) {
    setBusy(true);
    setError();
    try {
      const base = { id: selected.id, expectedRevision: selected.revision };
      if (tab === "grading")
        await call("reviewGradingSubmission", {
          ...base,
          status: v.status,
          reason:
            v.status === "IN_REVIEW"
              ? "REVIEW_STARTED"
              : v.status === "READY_TO_SEND"
                ? "INTAKE_APPROVED"
                : v.reason,
          message: v.message,
        });
      else if (tab === "auctions")
        await call("reviewAuctionPlan", {
          ...base,
          decision: v.decision,
          message: v.message,
          clientReference: reference,
          operationsConfirmed: true,
        });
      else if (tab === "storage")
        await call("adminProcessStorageHolding", {
          ...base,
          action: v.action,
          message: v.message,
          evidenceReference: v.evidenceReference,
          observedAt: new Date(v.observedAt).toISOString(),
          internalLocation: v.internalLocation,
          clientReference: reference,
          operationsConfirmed: true,
        });
      else if (tab === "support")
        await call("reviewGradingCase", {
          ...base,
          status: v.status,
          reason: v.reason,
          message: v.message,
          nextUpdateAt: v.nextUpdateAt
            ? new Date(v.nextUpdateAt).toISOString()
            : undefined,
        });
      setSelected();
      r.reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  const storageActions = {
    REQUESTED: ["RECEIVE", "REJECT_INTAKE"],
    WITHDRAWAL_REQUESTED: ["READY_FOR_RELEASE"],
    RELEASE_READY: ["HAND_OVER"],
  };
  return (
    <section className="market-section">
      <SectionTitle
        eyebrow="AUTHORIZED OPERATIONS"
        title="Service operations"
      />
      <Alert
        type="info"
        message="Operator reports must describe actual actions. They do not perform bank payments, carrier calls or certificate verification."
      />
      <Feedback error={error} />
      <Tabs
        activeKey={tab}
        onChange={(v) => {
          setTab(v);
          setCursor();
          setSelected();
        }}
        items={Object.entries(queues).map(([key, v]) => ({
          key,
          label: v.label,
        }))}
      />
      <Resource resource={r}>
        {(page) => (
          <>
            <Table
              rowKey="id"
              pagination={false}
              dataSource={page.items}
              columns={[
                { title: "Reference", dataIndex: "id" },
                {
                  title: "Service",
                  render: (_, v) =>
                    v.title || v.packageCode || statusText(v.kind) || "Storage",
                },
                {
                  title: "Status",
                  dataIndex: "status",
                  render: (v) => <Status value={v} />,
                },
                {
                  title: "Updated",
                  render: (_, v) => date(v.updatedAt || v.createdAt),
                },
                {
                  title: "Action",
                  render: (_, v) => (
                    <Button loading={busy} onClick={() => inspect(v)}>
                      Review record
                    </Button>
                  ),
                },
              ]}
            />
            <PageButtons {...{ page, cursor, setCursor }} />
          </>
        )}
      </Resource>
      <Modal
        open={!!selected}
        title={q.label}
        onCancel={() => setSelected()}
        footer={null}
        destroyOnHidden
      >
        {selected && (
          <>
            <Feedback error={error} />
            <Status value={selected.status} />
            <p>{selected.title || selected.id}</p>
            {selected.cards && (
              <Table
                rowKey="reference"
                pagination={false}
                dataSource={selected.cards}
                columns={[
                  { title: "Card", dataIndex: "name" },
                  { title: "Reference", dataIndex: "reference" },
                  { title: "Declared value", dataIndex: "declaredValue" },
                ]}
              />
            )}
            <p className="preserve-text">{selected.details}</p>
            {selected.configuration && (
              <Card title="Proposed auction terms">
                {Object.entries(selected.configuration).map(([key, value]) => (
                  <p key={key}>
                    <b>{key.replace(/([A-Z])/g, " $1")}: </b>
                    {String(value)}
                  </p>
                ))}
              </Card>
            )}
            {selected.contract && (
              <>
                <p>{selected.contract.terms}</p>
                <p>
                  {selected.agreedFeeTotal} {selected.currency} · ends{" "}
                  {date(selected.endsAt)}
                </p>
              </>
            )}
            {
              <Form autoComplete="off" layout="vertical" onFinish={save}>
                {tab === "support" && (
                  <>
                    <Form.Item
                      name="status"
                      label="Inquiry decision"
                      rules={[{ required: true }]}
                    >
                      <Select
                        options={["IN_REVIEW", "RESOLVED", "DISMISSED"].map(
                          (value) => ({ value, label: statusText(value) }),
                        )}
                      />
                    </Form.Item>
                    <Form.Item
                      noStyle
                      shouldUpdate={(a, b) => a.status !== b.status}
                    >
                      {({ getFieldValue }) => (
                        <Form.Item
                          name="reason"
                          label="Reason"
                          rules={[{ required: true }]}
                        >
                          <Select
                            options={(
                              {
                                IN_REVIEW: [
                                  "ACKNOWLEDGED",
                                  "UPDATE_REQUESTED",
                                  "STATUS_UPDATE",
                                ],
                                RESOLVED: [
                                  "LOCATION_CONFIRMED",
                                  "PROGRESS_CONFIRMED",
                                  "INVESTIGATION_COMPLETED",
                                ],
                                DISMISSED: [
                                  "DUPLICATE",
                                  "NO_ISSUE",
                                  "INSUFFICIENT_INFORMATION",
                                ],
                              }[getFieldValue("status")] || []
                            ).map((value) => ({
                              value,
                              label: statusText(value),
                            }))}
                          />
                        </Form.Item>
                      )}
                    </Form.Item>
                    <Form.Item
                      name="nextUpdateAt"
                      label="Next update (local time, if applicable)"
                    >
                      <DatePicker showTime style={{ width: "100%" }} />
                    </Form.Item>
                  </>
                )}
                {tab === "grading" && (
                  <>
                    <Form.Item
                      name="status"
                      label="Decision"
                      rules={[{ required: true }]}
                    >
                      <Select
                        options={["IN_REVIEW", "READY_TO_SEND", "REJECTED"].map(
                          (value) => ({ value, label: statusText(value) }),
                        )}
                      />
                    </Form.Item>
                    <Form.Item
                      noStyle
                      shouldUpdate={(a, b) => a.status !== b.status}
                    >
                      {({ getFieldValue }) =>
                        getFieldValue("status") === "REJECTED" && (
                          <Form.Item
                            name="reason"
                            label="Reason"
                            rules={[{ required: true }]}
                          >
                            <Select
                              options={[
                                "INVALID_DETAILS",
                                "SERVICE_UNAVAILABLE",
                                "OTHER",
                              ].map((value) => ({
                                value,
                                label: statusText(value),
                              }))}
                            />
                          </Form.Item>
                        )
                      }
                    </Form.Item>
                  </>
                )}
                {tab === "auctions" && (
                  <Form.Item
                    name="decision"
                    label="Decision"
                    rules={[{ required: true }]}
                  >
                    <Select
                      options={[
                        "APPROVED",
                        "NEEDS_INFO",
                        "REJECTED",
                        "CANCELLED",
                      ].map((value) => ({ value, label: statusText(value) }))}
                    />
                  </Form.Item>
                )}
                {tab === "storage" && (
                  <>
                    <Form.Item
                      name="action"
                      label="Actual warehouse action"
                      rules={[{ required: true }]}
                    >
                      <Select
                        options={(storageActions[selected.status] || []).map(
                          (value) => ({ value, label: statusText(value) }),
                        )}
                      />
                    </Form.Item>
                    <Form.Item
                      name="evidenceReference"
                      label="Private evidence reference (UUID)"
                      rules={[{ required: true }]}
                    >
                      <Input autoComplete="off" />
                    </Form.Item>
                    <Form.Item
                      name="observedAt"
                      label="When the action actually happened"
                      rules={[{ required: true }]}
                    >
                      <DatePicker showTime style={{ width: "100%" }} />
                    </Form.Item>
                    <Form.Item
                      name="internalLocation"
                      label="Internal storage location"
                    >
                      <Input autoComplete="off" />
                    </Form.Item>
                  </>
                )}
                <Form.Item
                  name="message"
                  label="Message for the owner"
                  rules={[{ required: true }]}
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
                              Error("Confirm the actual decision or action."),
                            ),
                    },
                  ]}
                >
                  <Checkbox>
                    I checked this record and confirm this decision or actual
                    action.
                  </Checkbox>
                </Form.Item>
                <Button type="primary" htmlType="submit" loading={busy}>
                  Confirm update
                </Button>
              </Form>
            }
          </>
        )}
      </Modal>
    </section>
  );
}
