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
  Timeline,
} from "antd";
import { call } from "../api/marketplace/request";
import { listAddresses } from "../api/marketplace/account";
import { Resource, Feedback, Status, date, useResource } from "./shared";
/** Next-step requests use the owner's actual confirmed result and current signed offers. */
export default function GradingNextSteps({ submission, results }) {
  const latest = results.find((r) => r.isLatest && !r.isDemo);
  const choice = latest?.ownerDecision?.requestedAction;
  const [mode, setMode] = useState(),
    [offer, setOffer] = useState(),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(),
    [success, setSuccess] = useState(),
    [reference, setReference] = useState();
  const [returnCursor, setReturnCursor] = useState();
  const addresses = useResource(listAddresses);
  const returns = useResource(
    () => call("myGradingReturns", { beforeId: returnCursor }),
    [returnCursor],
  );
  async function act(work) {
    setBusy(true);
    setError();
    try {
      await work();
      returns.reload();
      setSuccess("Your request was saved.");
      return true;
    } catch (e) {
      setError(e);
      return false;
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <h3>Confirmed next-step requests</h3>
      <Feedback error={error} success={success} />
      {choice === "RETURN_DOMESTIC" && (
        <Button
          onClick={() => {
            setReference(crypto.randomUUID());
            setMode("return");
          }}
        >
          Request return to my address
        </Button>
      )}
      {choice === "LIST_FOR_SALE" && (
        <Button
          loading={busy}
          onClick={async () => {
            setBusy(true);
            setError();
            try {
              setOffer(
                await call("myGradingListingOffer", {
                  submissionId: submission.id,
                }),
              );
              setReference(crypto.randomUUID());
              setMode("listing");
            } catch (e) {
              setError(e);
            } finally {
              setBusy(false);
            }
          }}
        >
          Review card listing offer
        </Button>
      )}
      {choice === "HOLD" && <a href="#/warehouse">Review storage agreement</a>}
      <Resource resource={returns}>
        {(page) => (
          <>
            <div className="services-grid">
              {page.items
                .filter((p) => p.submissionId === submission.id)
                .map((p) => (
                  <Card key={p.id} title="Return shipment">
                    <Status value={p.status} />
                    <p>
                      {p.carrier} · {p.trackingNumber}
                    </p>
                    <p>
                      {p.address?.recipient} · {p.address?.city}
                    </p>
                    <Timeline
                      items={p.events?.map((e) => ({
                        children: (
                          <>
                            <Status value={e.status} />
                            <p>
                              {e.message} · {date(e.createdAt)}
                            </p>
                          </>
                        ),
                      }))}
                    />
                    {p.status === "DELIVERED" && (
                      <Button
                        onClick={() => {
                          const nonce = crypto.randomUUID();
                          Modal.confirm({
                            title:
                              "Have you actually received and checked the cards?",
                            onOk: async () => {
                              if (
                                !(await act(() =>
                                  call("confirmMyGradingReturn", {
                                    id: p.id,
                                    expectedRevision: p.revision,
                                    clientReference: nonce,
                                    operationsConfirmed: true,
                                  }),
                                ))
                              )
                                throw Error("Receipt could not be confirmed.");
                            },
                          });
                        }}
                      >
                        Confirm actual receipt
                      </Button>
                    )}
                  </Card>
                ))}
            </div>
            <div className="pagination">
              {returnCursor && (
                <Button onClick={() => setReturnCursor()}>
                  First return page
                </Button>
              )}
              {page.hasNextPage && (
                <Button onClick={() => setReturnCursor(page.endId)}>
                  Older returns
                </Button>
              )}
            </div>
          </>
        )}
      </Resource>
      <Modal
        open={!!mode}
        title={
          mode === "return"
            ? "Confirm return address"
            : "Request a card listing"
        }
        onCancel={() => setMode()}
        footer={null}
        destroyOnHidden
      >
        <Feedback error={error} />
        <Form
          autoComplete="off"
          layout="vertical"
          onFinish={async (v) => {
            const work =
              mode === "return"
                ? () =>
                    call("requestMyGradingReturn", {
                      submissionId: submission.id,
                      expectedSubmissionRevision: submission.revision,
                      addressId: v.addressId,
                      confirmAddress: true,
                      operationsConfirmed: true,
                      clientReference: reference,
                    })
                : () =>
                    call("requestMyGradingListing", {
                      submissionId: submission.id,
                      expectedSubmissionRevision: offer.submissionRevision,
                      offerDigest: offer.offerDigest,
                      currency: offer.currency,
                      cardReference: v.cardReference,
                      condition: v.condition,
                      language: v.language,
                      price: v.price,
                      title: v.title,
                      sellerNote: v.sellerNote,
                      clientReference: reference,
                      operationsConfirmed: true,
                    });
            if (await act(work)) setMode();
          }}
        >
          {mode === "return" ? (
            <>
              <Resource resource={addresses}>
                {(rows) => (
                  <Form.Item
                    name="addressId"
                    label="My saved delivery address"
                    rules={[{ required: true }]}
                  >
                    <Select
                      options={rows.map((a) => ({
                        value: a.id,
                        label: `${a.recipient} · ${a.streetLine1}, ${a.city}, ${a.country}`,
                      }))}
                    />
                  </Form.Item>
                )}
              </Resource>
              <p>
                Review the full saved address in your account before confirming.
                This creates a request, not a carrier booking.
              </p>
              <a href="#/account">Manage saved addresses</a>
            </>
          ) : (
            offer && (
              <>
                <p>{offer.terms}</p>
                <p>
                  Listing currency: {offer.currency}. Approval creates an
                  unpublished draft, not inventory or custody.
                </p>
                <Form.Item
                  name="cardReference"
                  label="Your graded card"
                  rules={[{ required: true }]}
                >
                  <Select
                    options={offer.cards.map((c) => ({
                      value: c.reference,
                      label: `${c.name} · ${c.grade || c.outcome}`,
                    }))}
                  />
                </Form.Item>
                {[
                  ["condition", offer.conditions],
                  ["language", offer.languages],
                ].map(([name, values]) => (
                  <Form.Item
                    key={name}
                    name={name}
                    label={name}
                    rules={[{ required: true }]}
                  >
                    <Select
                      options={values.map((value) => ({ value, label: value }))}
                    />
                  </Form.Item>
                ))}
                <Form.Item
                  name="price"
                  label={`Asking price (${offer.currency})`}
                  rules={[{ required: true }]}
                >
                  <Input autoComplete="off" inputMode="decimal" />
                </Form.Item>
                <Form.Item name="title" label="Listing title (optional)">
                  <Input autoComplete="off" />
                </Form.Item>
                <Form.Item name="sellerNote" label="Note to the reviewer">
                  <Input.TextArea autoComplete="off" />
                </Form.Item>
              </>
            )
          )}
          <Form.Item
            name="confirmed"
            valuePropName="checked"
            rules={[
              {
                validator: (_, v) =>
                  v
                    ? Promise.resolve()
                    : Promise.reject(
                        Error("Review and confirm these details."),
                      ),
              },
            ]}
          >
            <Checkbox>
              I reviewed these details and agree to this request.
            </Checkbox>
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={busy}>
            Confirm request
          </Button>
        </Form>
      </Modal>
    </>
  );
}
