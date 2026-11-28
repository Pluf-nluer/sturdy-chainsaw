// Copyright (C) 2026 cxtra contributors. SPDX-License-Identifier: AGPL-3.0-only
import React, { useEffect, useRef, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  DatePicker,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Tag,
} from "antd";
import { FollowButton } from "./Notifications";
import MaterialIcon from "../MaterialIcon";
import { call } from "../api/marketplace/request";
import { inventory } from "../api/marketplace/seller";
import {
  Feedback,
  ProductImage,
  Resource,
  SectionTitle,
  SignInGate,
  Status,
  money,
  useResource,
  navigate,
} from "./shared";
const cash = (v, a) => money({ amount: v, currency: a.currency });
const time = (v) => new Date(v).toLocaleString();
const notice =
  "Bids and results are stored on the platform. Payment and participation guarantees are simulated: no bank charge, verified PSP hold, stock reservation or shipping order is created.";
function useAuctionFeed(loader, deps) {
  const r = useResource(loader, deps);
  const refresh = useRef(r.reload);
  refresh.current = r.reload;
  const loading = useRef(r.loading);
  loading.current = r.loading;
  useEffect(() => {
    const id = setInterval(() => {
      if (!loading.current && document.visibilityState !== "hidden")
        refresh.current();
    }, 5000);
    const focus = () => {
      if (!loading.current) refresh.current();
    };
    window.addEventListener("focus", focus);
    return () => {
      clearInterval(id);
      window.removeEventListener("focus", focus);
    };
  }, deps);
  return r;
}
function useAuctionClock() {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return now;
}
function AuctionCountdown({ auction, now }) {
  const start = Date.parse(auction.startsAt), end = Date.parse(auction.endsAt);
  if (!Number.isFinite(start) || !Number.isFinite(end))
    return <p>Time remaining is unavailable.</p>;
  if (auction.status !== "OPEN" || now >= end)
    return <p>Bidding has ended.</p>;
  const waiting = now < start;
  let seconds = Math.max(0, Math.ceil(((waiting ? start : end) - now) / 1000));
  const days = Math.floor(seconds / 86400); seconds %= 86400;
  const hours = Math.floor(seconds / 3600); seconds %= 3600;
  const minutes = Math.floor(seconds / 60); seconds %= 60;
  const unit = (value, label) => `${value} ${label}${value === 1 ? "" : "s"}`;
  return <p role="timer" aria-label="Auction time remaining">
    {waiting ? "Starts in" : "Ends in"} {unit(days, "day")} {unit(hours, "hour")} {unit(minutes, "minute")} {unit(seconds, "second")}
  </p>;
}
export function Auctions({ user, requireLogin }) {
  const now = useAuctionClock();
  const [before, setBefore] = useState();
  const r = useAuctionFeed(
    () => call("marketplaceAuctions", { before }),
    [before, user?.id],
  );
  return (
    <section className="market-section">
      <SectionTitle eyebrow="THE NEXT GREAT FIND" title="Auctions">
        {["SELLER", "ADMIN"].includes(user?.role) && <a href="#/seller/auctions"><MaterialIcon name="gavel" /> Create an auction</a>}
      </SectionTitle>
      <Alert
        type="info"
        showIcon
        message="Pay after winning · simulated payment"
        description={notice}
      />
      <Resource resource={r}>
        {(page) => (
          <>
            <div className="services-grid feedback">
              {page.items.map((a) => (
                <a key={a.id} href={`#/auction/${a.id}`}>
                  <Card
                    title={a.title}
                    cover={
                      <div className="auction-image">
                        <ProductImage product={a.product} />
                      </div>
                    }
                  >
                    <Status value={a.status} />
                    {a.isFuzcakeData && <Tag>Fuzcake data</Tag>}
                    <AuctionCountdown auction={a} now={now} />
                    {a.myOffer && <Status value={a.myOffer.status} />}
                    <p>{a.product.storeName}</p>
                    <strong>
                      {cash(a.currentAmount || a.startingPrice, a)}
                    </strong>
                    <p>
                      {a.bidCount} bids · Ends {time(a.endsAt)}
                    </p>
                  </Card>
                </a>
              ))}
            </div>
            {!page.items.length && (
              <Empty description="No auctions published yet." />
            )}
            <div className="pagination">
              {before && (
                <Button onClick={() => setBefore()}>First page</Button>
              )}
              {page.hasNextPage && (
                <Button onClick={() => setBefore(page.endId)}>
                  More auctions
                </Button>
              )}
            </div>
          </>
        )}
      </Resource>
      <p>
        <a href="#/auction-previews">Browse configuration previews</a>
      </p>
      {!user && <SignInGate requireLogin={requireLogin} />}
    </section>
  );
}
export function AuctionDetail({ id, user, requireLogin }) {
  const now = useAuctionClock();
  const [modal, contextHolder] = Modal.useModal();
  const r = useAuctionFeed(
    () => call("marketplaceAuction", { id }),
    [id, user?.id],
  );
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(),
    [success, setSuccess] = useState(""),
    [agreed, setAgreed] = useState(false),
    [value, setValue] = useState();
  // Keep an uncertain mutation's exact UUID and payload available for safe replay.
  const [pending, setPending] = useState();
  async function send(payload) {
    setBusy(true);
    setError();
    setSuccess("");
    setPending(payload);
    try {
      await call("actOnMarketplaceAuction", payload);
      setPending();
      setSuccess("Saved. The latest auction state is shown below.");
      r.reload();
    } catch (e) {
      setError(e);
      if (e.definitive) setPending();
      r.reload();
    } finally {
      setBusy(false);
    }
  }
  function act(a, action, extra = {}) {
    if (!user) return requireLogin();
    const payload = {
      id: a.id,
      action,
      expectedRevision: a.revision,
      clientReference: crypto.randomUUID(),
      simulationAccepted: true,
      ...extra,
    };
    modal.confirm({
      title:
        action === "PAY_SIMULATED"
          ? "Confirm simulated payment?"
          : "Confirm auction action?",
      content:
        action === "PAY_SIMULATED"
          ? `Record ${cash(a.myOffer.total, a)} as simulated payment. No money will be charged.`
          : notice,
      onOk: () => send(payload),
    });
  }
  return (
    <section className="market-section">
      {contextHolder}
      <a href="#/auctions">
        <MaterialIcon name="gavel" /> All auctions
      </a>
      <Feedback error={error} success={success} />
      {pending && (
        <Alert
          type="warning"
          className="feedback"
          message="The action outcome needs checking"
          description="Other actions are paused. Review the latest state; replaying this same request is safe and cannot duplicate a bid or payment."
          action={
            <Button disabled={busy} onClick={() => send(pending)}>
              Check / replay request
            </Button>
          }
        />
      )}
      <Resource resource={r}>
        {(a) => (
          <>
            <SectionTitle eyebrow={a.product.storeName} title={a.title} />
            <div className="product-detail">
              <div className="detail-image">
                <ProductImage product={a.product} />
              </div>
              <div>
                <Status value={a.status} />
                    {a.isFuzcakeData && <Tag>Fuzcake data</Tag>}
                    <AuctionCountdown auction={a} now={now} />
                <FollowButton
                  user={user}
                  requireLogin={requireLogin}
                  kind="AUCTION"
                  objectId={a.id}
                  label="auction"
                />
                <p>
                  Starts {time(a.startsAt)}
                  <br />
                  Ends {time(a.endsAt)}
                </p>
                <div className="auction-price">
                  {cash(a.currentAmount || a.startingPrice, a)}
                </div>
                <p>
                  {a.bidCount} bids · Increment {cash(a.bidIncrement, a)}
                </p>
                <p>
                  Customer fee {cash(a.buyerFee, a)} · Payment due within{" "}
                  {a.paymentHours} hours
                </p>
                <p>
                  Simulated participation guarantee:{" "}
                  {cash(a.guaranteeAmount, a)}
                </p>
                <p style={{ whiteSpace: "pre-wrap" }}>{a.terms}</p>
                <Alert
                  type="info"
                  message="Simulated postpaid settlement"
                  description={notice}
                />
                {!user ? (
                  <SignInGate requireLogin={requireLogin} />
                ) : (
                  <>
                    {a.biddingOpen && now >= Date.parse(a.startsAt) && now < Date.parse(a.endsAt) && !a.isOwner && (
                      <div className="feedback">
                        <label htmlFor="bid-value">
                          Your bid (minimum {cash(a.nextMinimum, a)})
                        </label>
                        <Input
                          id="bid-value"
                          autoComplete="off"
                          inputMode="decimal"
                          value={value ?? a.nextMinimum}
                          onChange={(e) => setValue(e.target.value)}
                        />
                        <Checkbox
                          checked={agreed}
                          onChange={(e) => setAgreed(e.target.checked)}
                        >
                          I accept the terms, fees and simulated guarantee; I
                          pay after winning.
                        </Checkbox>
                        <Button
                          className="feedback"
                          type="primary"
                          icon={<MaterialIcon name="gavel" />}
                          disabled={!agreed || !!pending}
                          loading={busy}
                          onClick={() =>
                            act(a, "BID", {
                              value: value ?? a.nextMinimum,
                              termsAccepted: true,
                              guaranteeAccepted: true,
                            })
                          }
                        >
                          Place bid
                        </Button>
                      </div>
                    )}
                    {a.myBid && <p>Your highest bid: {cash(a.myBid, a)}</p>}
                    {a.myOffer && (
                      <Card
                        className="feedback"
                        title={
                          a.myOffer.kind === "SCO"
                            ? "Your second chance offer"
                            : "Your auction result"
                        }
                      >
                        <Status value={a.myOffer.status} />
                        <p>
                          Your own bid: {cash(a.myOffer.amount, a)} · Fee:{" "}
                          {cash(a.myOffer.fee, a)}
                        </p>
                        <strong>Total {cash(a.myOffer.total, a)}</strong>
                        <p>Deadline {time(a.myOffer.expiresAt)}</p>
                        {a.myOffer.status === "OFFERED" &&
                          !a.myOffer.paymentExpired && (
                            <>
                              <p>
                                Accepting creates a new payment deadline.
                                Declining has no penalty.
                              </p>
                              <Checkbox
                                checked={agreed}
                                onChange={(e) => setAgreed(e.target.checked)}
                              >
                                I accept these terms and reconfirm the simulated
                                guarantee.
                              </Checkbox>
                              <div className="auction-actions">
                                <Button
                                  disabled={!agreed || busy || !!pending}
                                  onClick={() =>
                                    act(a, "ACCEPT_SCO", {
                                      offerId: a.myOffer.id,
                                      termsAccepted: true,
                                      guaranteeAccepted: true,
                                    })
                                  }
                                >
                                  Accept SCO
                                </Button>
                                <Button
                                  disabled={busy || !!pending}
                                  onClick={() =>
                                    act(a, "DECLINE_SCO", {
                                      offerId: a.myOffer.id,
                                    })
                                  }
                                >
                                  Decline without penalty
                                </Button>
                              </div>
                            </>
                          )}
                        {a.myOffer.status === "PAYMENT_DUE" &&
                          !a.myOffer.paymentExpired && (
                            <Button
                              type="primary"
                              disabled={!!pending}
                              loading={busy}
                              onClick={() =>
                                act(a, "PAY_SIMULATED", {
                                  offerId: a.myOffer.id,
                                })
                              }
                            >
                              Simulate payment and confirm
                            </Button>
                          )}
                        {a.myOffer.status === "PAYMENT_DUE" &&
                          a.myOffer.paymentExpired && (
                            <Alert
                              type="warning"
                              message="Payment deadline passed. Seller review is required before a second chance invitation."
                            />
                          )}
                        {a.myOffer.status === "PAID_SIMULATED" && (
                          <Alert
                            type="success"
                            message="Simulated payment confirmed. No actual funds were received."
                          />
                        )}
                      </Card>
                    )}
                    {a.isOwner && (
                      <SellerSettlement
                        auction={a}
                        act={act}
                        busy={busy || !!pending}
                      />
                    )}
                  </>
                )}
              </div>
            </div>
          </>
        )}
      </Resource>
    </section>
  );
}
function SellerSettlement({ auction: a, act, busy }) {
  const [reason, setReason] = useState("");
  const due = a.offers.find((o) => o.status === "PAYMENT_DUE");
  return (
    <Card className="feedback" title="Seller settlement & SCO">
      <p>
        SCO uses the next eligible participant’s own highest bid and the
        published fee. Invitations require your decision; declining or expiry
        has no penalty.
      </p>
      {a.offers.map((o) => (
        <p key={o.id}>
          {o.kind} · {cash(o.amount, a)} + {cash(o.fee, a)} · {o.status} ·{" "}
          {time(o.expiresAt)}
        </p>
      ))}
      {a.status === "AWAITING_PAYMENT" && due?.paymentExpired && (
        <>
          <Input.TextArea
            autoComplete="off"
            aria-label="Nonpayment review"
            placeholder="Record the completed nonpayment/dispute review (minimum 10 characters)"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
          <Button
            disabled={busy || reason.trim().length < 10}
            onClick={() => act(a, "RESOLVE_FAILURE", { reason })}
          >
            Confirm review completed
          </Button>
        </>
      )}
      {a.status === "SCO_READY" && (
        <Button
          type="primary"
          disabled={busy}
          onClick={() => act(a, "INVITE_SCO")}
        >
          Invite next eligible bidder (SCO)
        </Button>
      )}
    </Card>
  );
}
export function SellerAuctions({user}) {
  const [open, setOpen] = useState(false),
    [error, setError] = useState(),
    [busy, setBusy] = useState(false),
    [before, setBefore] = useState(),
    [productCursor, setProductCursor] = useState(),
    [attempt, setAttempt] = useState();
  const r = useAuctionFeed(
    () => call("marketplaceAuctions", { mine: true, before }),
    [before],
  );
  const products = useResource(() => inventory(productCursor), [productCursor]);
  const [form] = Form.useForm();
  async function create(payload) {
    setBusy(true);
    setError();
    setAttempt(payload);
    try {
      const result = await call("createMarketplaceAuction", payload);
      setAttempt();
      setOpen(false);
      r.reload();
      navigate(`/auction/${result.auction.id}`);
    } catch (e) {
      setError(e);
      if (e.definitive) setAttempt();
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="market-section">
      <SectionTitle eyebrow="SELLER STUDIO" title="Your auctions">
        {["SELLER", "ADMIN"].includes(user?.role) && <Button type="primary" icon={<MaterialIcon name="gavel" />} onClick={() => setOpen(true)}>Create auction</Button>}
      </SectionTitle>
      <p>
        <a href="#/seller">Seller studio</a> ·{" "}
        <a href="#/seller/auction-plans">Configuration plans & previews</a>
      </p>
      <Alert
        type="info"
        message="Pay after winning · simulated payment"
        description={notice}
      />
      <Feedback error={error} />
      <Resource resource={r}>
        {(page) => (
          <>
            <div className="services-grid feedback">
              {page.items.map((a) => (
                <a key={a.id} href={`#/auction/${a.id}`}>
                  <Card title={a.title}>
                    <Status value={a.status} />
                    <p>
                      {a.bidCount} bids ·{" "}
                      {cash(a.currentAmount || a.startingPrice, a)}
                    </p>
                    <p>Ends {time(a.endsAt)}</p>
                  </Card>
                </a>
              ))}
            </div>
            {!page.items.length && (
              <Empty description="Create your first auction." />
            )}
            <div className="pagination">
              {before && (
                <Button onClick={() => setBefore()}>First page</Button>
              )}
              {page.hasNextPage && (
                <Button onClick={() => setBefore(page.endId)}>
                  More auctions
                </Button>
              )}
            </div>
          </>
        )}
      </Resource>
      <Modal
        open={open}
        title="Create a marketplace auction"
        width={680}
        footer={null}
        onCancel={() => !busy && setOpen(false)}
      >
        <Feedback error={error} />
        {attempt ? (
          <Alert
            type="warning"
            message="Check the creation outcome before editing"
            action={
              <Button loading={busy} onClick={() => create(attempt)}>
                Check / replay request
              </Button>
            }
          />
        ) : (
          <Form
            form={form}
            layout="vertical"
            autoComplete="off"
            initialValues={{
              currency: "VND",
              buyerFee: "0",
              guaranteeAmount: "0",
              paymentHours: 24,
              terms:
                "Pay after winning. Payment and participation guarantees are simulated. SCO invitations use your own bid plus the published customer fee; declining an invitation has no penalty.",
            }}
            onFinish={(v) => {
              const { productId, confirmed, ...input } = v;
              create({
                productId,
                input: {
                  ...input,
                  startsAt: input.startsAt.toISOString(),
                  endsAt: input.endsAt.toISOString(),
                },
                clientReference: crypto.randomUUID(),
                simulationAccepted: true,
              });
            }}
          >
            <Form.Item
              name="productId"
              label="Your product"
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
                  First products
                </Button>
              )}
              {products.data?.length === 30 && (
                <Button
                  onClick={() => setProductCursor(products.data.at(-1).id)}
                >
                  More products
                </Button>
              )}
            </div>
            <Form.Item
              name="title"
              label="Auction title"
              rules={[{ required: true, max: 250 }]}
            >
              <Input autoComplete="off" />
            </Form.Item>
            <Form.Item
              name="terms"
              label="Published participation, cancellation and SCO terms"
              rules={[{ required: true, max: 10000 }]}
            >
              <Input.TextArea autoComplete="off" rows={4} />
            </Form.Item>
            <Form.Item
              name="currency"
              label="Currency"
              rules={[{ required: true }]}
            >
              <Select
                options={["VND", "USD", "EUR"].map((value) => ({
                  value,
                  label: value,
                }))}
              />
            </Form.Item>
            {[
              ["startingPrice", "Starting price"],
              ["bidIncrement", "Bid increment"],
              ["buyerFee", "Customer fee"],
              ["guaranteeAmount", "Simulated participation guarantee"],
            ].map(([name, label]) => (
              <Form.Item
                key={name}
                name={name}
                label={label}
                rules={[{ required: true }]}
              >
                <Input autoComplete="off" inputMode="decimal" />
              </Form.Item>
            ))}
            <Form.Item
              name="paymentHours"
              label="Payment / SCO deadline (hours, 1–168)"
              rules={[{ required: true }]}
            >
              <InputNumber autoComplete="off" min={1} max={168} />
            </Form.Item>
            <div className="form-row">
              {[
                ["startsAt", "Starts (local time)"],
                ["endsAt", "Ends (local time)"],
              ].map(([name, label]) => (
                <Form.Item
                  key={name}
                  name={name}
                  label={label}
                  rules={[{ required: true }]}
                >
                  <DatePicker showTime />
                </Form.Item>
              ))}
            </div>
            <Form.Item
              name="confirmed"
              valuePropName="checked"
              rules={[
                {
                  validator: (_, v) =>
                    v
                      ? Promise.resolve()
                      : Promise.reject(Error("Confirm before publishing.")),
                },
              ]}
            >
              <Checkbox>
                I own this product and accept publishing these terms with
                simulated postpaid settlement.
              </Checkbox>
            </Form.Item>
            <Button htmlType="submit" type="primary" loading={busy}>
              Publish auction
            </Button>
          </Form>
        )}
      </Modal>
    </section>
  );
}
