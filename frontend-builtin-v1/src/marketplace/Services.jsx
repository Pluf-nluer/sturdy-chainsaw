// Copyright (C) 2026 cxtra contributors. SPDX-License-Identifier: AGPL-3.0-only
import React, { useState } from "react";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Table,
  Tabs,
  Timeline,
} from "antd";
import MaterialIcon from "../MaterialIcon";
import GradingReview from "./GradingReview";
import GradingNextSteps from "./GradingNextSteps";
import WarehouseExtension from "./WarehouseExtension";
import * as api from "../api/marketplace/services";
import {
  Resource,
  SignInGate,
  Feedback,
  SectionTitle,
  Status,
  ProductImage,
  ProductCard,
  date,
  money,
  useResource,
  navigate,
  statusText,
} from "./shared";

/** Cursor navigation stays attached to its domain query; never infer a final page. */
export function PageButtons({ page, cursor, setCursor }) {
  return (
    <div className="pagination">
      {cursor && <Button onClick={() => setCursor()}>First page</Button>}
      {page.hasNextPage && (
        <Button onClick={() => setCursor(page.endId)}>
          Next page <MaterialIcon name="add" />
        </Button>
      )}
    </div>
  );
}
function Consent({ children = "I have reviewed and agree to these terms." }) {
  return (
    <Form.Item
      name="confirmed"
      valuePropName="checked"
      rules={[
        {
          validator: (_, v) =>
            v === true
              ? Promise.resolve()
              : Promise.reject(new Error("Please confirm before continuing.")),
        },
      ]}
    >
      <Checkbox>{children}</Checkbox>
    </Form.Item>
  );
}
/** Keep one request identity while a mutation is pending or its response is uncertain. */
function useAction(reload) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(),
    [success, setSuccess] = useState("");
  return {
    busy,
    error,
    success,
    run: async (work, quiet = false) => {
      if (busy) return false;
      setBusy(true);
      setError();
      setSuccess("");
      try {
        await work();
        if (!quiet) setSuccess("Your changes have been saved.");
        reload?.();
        return true;
      } catch (e) {
        setError(e);
        return false;
      } finally {
        setBusy(false);
      }
    },
  };
}
export function Grading({ user, requireLogin }) {
  const [tab, setTab] = useState("packages"),
    [cursor, setCursor] = useState(),
    [selected, setSelected] = useState();
  const packages = useResource(
    () => api.packages({ beforeId: cursor }),
    [cursor],
  );
  return (
    <section className="market-section">
      <SectionTitle
        eyebrow="CARE FOR YOUR COLLECTION"
        title="Grading services"
      />
      <p className="service-intro">
        Compare published packages, register your cards and follow their
        journey.
      </p>
      <Tabs
        activeKey={tab}
        onChange={(v) => {
          setTab(v);
          setCursor();
        }}
        items={[
          {
            key: "packages",
            label: "Packages",
            children: (
              <Resource resource={packages}>
                {(page) => (
                  <>
                    <div className="services-grid">
                      {page.items.map((p) => (
                        <Card
                          key={p.code}
                          title={p.name}
                          extra={
                            <span className="eyebrow">{p.organization}</span>
                          }
                        >
                          <p>{p.description}</p>
                          <strong className="service-price">
                            {money({
                              amount: p.feePerCard,
                              currency: p.currency,
                            })}
                            <small> / card</small>
                          </strong>
                          <p>
                            Handling:{" "}
                            {money({
                              amount: p.handlingFee,
                              currency: p.currency,
                            })}
                          </p>
                          <p>
                            {p.businessDaysMin}–{p.businessDaysMax} business
                            days · minimum {p.minimumCards} cards
                          </p>
                          <p>{p.timelineNote}</p>
                          <p>Included: {p.includedFees}</p>
                          <p>Excluded: {p.excludedFees}</p>
                          {p.delayNotice && (
                            <Alert type="warning" message={p.delayNotice} />
                          )}
                          <Button
                            block
                            type="primary"
                            onClick={() =>
                              user ? setSelected(p) : requireLogin()
                            }
                          >
                            Register cards{" "}
                            <MaterialIcon name="workspace_premium" />
                          </Button>
                        </Card>
                      ))}
                    </div>
                    {!page.items.length && (
                      <Empty description="No published packages available." />
                    )}
                    <PageButtons {...{ page, cursor, setCursor }} />
                  </>
                )}
              </Resource>
            ),
          },
          {
            key: "submissions",
            label: "My submissions",
            children: user ? (
              <SubmissionList />
            ) : (
              <SignInGate requireLogin={requireLogin} />
            ),
          },
        ]}
      />
      <Modal
        title={`Register cards · ${selected?.name || ""}`}
        open={!!selected}
        onCancel={() => setSelected()}
        footer={null}
        destroyOnHidden
      >
        {selected && (
          <RegisterGrading
            key={selected.code}
            plan={selected}
            done={() => {
              setSelected();
              setTab("submissions");
            }}
          />
        )}
      </Modal>
    </section>
  );
}
function RegisterGrading({ plan, done }) {
  const policy = useResource(api.config);
  const [reference] = useState(() => crypto.randomUUID());
  const a = useAction();
  return (
    <Resource resource={policy}>
      {(config) => (
        <>
          <p>{config.gradingSubmissions?.intakeInstructions}</p>
          <p>{config.gradingSubmissions?.responsibilityNotice}</p>
          <p>
            Fees: {money({ amount: plan.feePerCard, currency: plan.currency })}{" "}
            per card +{" "}
            {money({ amount: plan.handlingFee, currency: plan.currency })}{" "}
            handling. Submission does not record payment or physical receipt.
          </p>
          <Feedback error={a.error} />
          <Form
            autoComplete="off"
            layout="vertical"
            initialValues={{
              cards: [{ name: "", reference: "", declaredValue: "0" }],
            }}
            onFinish={async (v) => {
              if (
                await a.run(() =>
                  api.submitGrading({
                    packageCode: plan.code,
                    expectedPackageRevision: plan.revision,
                    termsVersion: config.gradingSubmissions.termsVersion,
                    acceptedTerms: true,
                    cards: v.cards,
                    clientReference: reference,
                  }),
                )
              )
                done();
            }}
          >
            <Form.List name="cards">
              {(fields, { add, remove }) => (
                <>
                  {fields.map(({ key, name, ...rest }) => (
                    <Card
                      key={key}
                      size="small"
                      className="feedback"
                      title={`Card ${name + 1}`}
                      extra={
                        fields.length > 1 && (
                          <Button
                            aria-label={`Remove card ${name + 1}`}
                            onClick={() => remove(name)}
                            icon={<MaterialIcon name="delete" />}
                          />
                        )
                      }
                    >
                      {[
                        ["reference", "Your card reference"],
                        ["name", "Card name"],
                        ["declaredValue", "Declared value"],
                        ["setName", "Set (optional)"],
                        ["number", "Card number (optional)"],
                        ["language", "Language (optional)"],
                      ].map(([field, label]) => (
                        <Form.Item
                          {...rest}
                          key={field}
                          name={[name, field]}
                          label={label}
                          rules={
                            ["reference", "name", "declaredValue"].includes(
                              field,
                            )
                              ? [{ required: true }]
                              : []
                          }
                        >
                          <Input
                            autoComplete="off"
                            inputMode={
                              field === "declaredValue" ? "decimal" : "text"
                            }
                          />
                        </Form.Item>
                      ))}
                    </Card>
                  ))}
                  <Button
                    onClick={() => add({ declaredValue: "0" })}
                    disabled={
                      fields.length >= config.gradingSubmissions?.maxCards
                    }
                    icon={<MaterialIcon name="add" />}
                  >
                    Add another card
                  </Button>
                </>
              )}
            </Form.List>
            <Consent />
            <Button
              type="primary"
              htmlType="submit"
              loading={a.busy}
              disabled={!config.gradingSubmissions?.enabled}
            >
              Submit registration
            </Button>
          </Form>
        </>
      )}
    </Resource>
  );
}
function SubmissionList() {
  const [cursor, setCursor] = useState();
  const r = useResource(() => api.submissions({ beforeId: cursor }), [cursor]);
  return (
    <Resource resource={r}>
      {(page) => (
        <>
          <Table
            rowKey="id"
            dataSource={page.items}
            pagination={false}
            columns={[
              { title: "Package", dataIndex: "packageCode" },
              { title: "Cards", dataIndex: "cardCount" },
              {
                title: "Status",
                dataIndex: "status",
                render: (v) => <Status value={v} />,
              },
              { title: "Registered", dataIndex: "createdAt", render: date },
              {
                title: "Journey",
                render: (_, row) => (
                  <Button onClick={() => navigate(`/grading/${row.id}`)}>
                    View submission
                  </Button>
                ),
              },
            ]}
          />
          <PageButtons {...{ page, cursor, setCursor }} />
        </>
      )}
    </Resource>
  );
}
export function GradingDetail({ id }) {
  const r = useResource(() => api.submission(id), [id]),
    progress = useResource(() => api.progress(id), [id]),
    results = useResource(() => api.results(id), [id]);
  return (
    <section className="market-section">
      <a href="#/grading">
        <MaterialIcon name="home" /> Grading services
      </a>
      <Resource resource={r}>
        {(s) => (
          <>
            <SectionTitle
              eyebrow="YOUR CARD JOURNEY"
              title={`Submission ${s.id}`}
            >
              <Status value={s.status} />
            </SectionTitle>
            <p>
              {s.cards.length} cards · {money(s.feeTotal)}
            </p>
            <Table
              rowKey="reference"
              pagination={false}
              dataSource={s.cards}
              columns={[
                { title: "Card", dataIndex: "name" },
                { title: "Reference", dataIndex: "reference" },
                { title: "Declared value", dataIndex: "declaredValue" },
              ]}
            />
            <h3>Journey overview</h3>
            <Resource resource={progress}>
              {(p) => (
                <div className="services-grid">
                  {p.components.map((c) => (
                    <Card key={c.key} title={statusText(c.key)}>
                      <Status value={c.availability} />
                      <p>
                        {c.totalCount == null
                          ? "Not available"
                          : `${c.totalCount} records`}
                      </p>
                      {c.latest && <Status value={c.latest.status} />}
                    </Card>
                  ))}
                </div>
              )}
            </Resource>
            <h3>Grading results</h3>
            <Resource resource={results}>
              {(rows) =>
                rows.length ? (
                  rows.map((row) => (
                    <Card
                      key={row.id}
                      className="feedback"
                      title={`Result version ${row.version}`}
                    >
                      <Status value={row.isDemo ? "DEMO" : row.source} />
                      <p>{row.publicMessage}</p>
                      <p>
                        Certificate verification:{" "}
                        {row.certificateVerified ? "Verified" : "Not verified"}
                      </p>
                      <Table
                        rowKey="reference"
                        dataSource={row.cards}
                        pagination={false}
                        columns={[
                          { title: "Card", dataIndex: "name" },
                          { title: "Outcome", dataIndex: "outcome" },
                          { title: "Grade", dataIndex: "grade" },
                          {
                            title: "Certificate",
                            dataIndex: "certificateNumber",
                          },
                        ]}
                      />
                    </Card>
                  ))
                ) : (
                  <Empty description="Results have not been recorded." />
                )
              }
            </Resource>
            <GradingReview
              submission={s}
              results={results.data || []}
              reload={() => {
                r.reload();
                progress.reload();
                results.reload();
              }}
            />
            <GradingNextSteps submission={s} results={results.data || []} />
            <div className="service-links">
              <a href="#/warehouse">
                Manage storage <MaterialIcon name="search" />
              </a>
              <a href="#/support">
                Get help <MaterialIcon name="support_agent" />
              </a>
            </div>
          </>
        )}
      </Resource>
    </section>
  );
}
export function Warehouse() {
  const [cursor, setCursor] = useState(),
    [offer, setOffer] = useState(),
    [selected, setSelected] = useState();
  const r = useResource(() => api.holdings({ beforeId: cursor }), [cursor]);
  const submissions = useResource(() => api.submissions({}));
  const a = useAction(r.reload);
  const [reference, setReference] = useState(() => crypto.randomUUID());
  const transitions = {
    REQUESTED: ["CANCEL", "Cancel request"],
    STORED: ["REQUEST_WITHDRAWAL", "Request withdrawal"],
    WITHDRAWAL_REQUESTED: ["CANCEL_WITHDRAWAL", "Keep in storage"],
    HANDED_OVER: ["CONFIRM_RELEASE", "Confirm actual receipt"],
  };
  return (
    <section className="market-section">
      <SectionTitle eyebrow="SAFEKEEPING" title="Your stored collection" />
      <p className="service-intro">
        Storage keeps cards in custody after grading. First confirm your grading
        result with the HOLD choice, review the storage agreement, then follow
        intake, extensions and release. Agreed fees are not a payment receipt.
      </p>
      <Feedback {...a} />
      <Card title="Request storage after grading">
        <p>
          New to this workflow? <a href="#/grading">Start with grading</a>.
          Confirm the returned result and choose HOLD before requesting storage.
          An operator records physical custody; a request alone does not mean
          cards have arrived.
        </p>
        <Resource resource={submissions}>
          {(page) => (
            <>
              <Select
                aria-label="Select submission for storage"
                placeholder="Choose your submission"
                style={{ minWidth: 260 }}
                value={selected}
                options={page.items
                  .filter((s) => s.status === "RESULT_CONFIRMED")
                  .map((s) => ({
                    value: s.id,
                    label: `${s.packageCode} · ${s.id}`,
                  }))}
                onChange={setSelected}
              />
              <Button
                loading={a.busy}
                disabled={!selected}
                onClick={() =>
                  a.run(async () => {
                    setOffer(await api.storageOffer(selected));
                    setReference(crypto.randomUUID());
                  }, true)
                }
              >
                Review storage offer
              </Button>
              <p className="muted">
                Only eligible, confirmed manual grading results can enter
                storage. Ineligible submissions are rejected by the platform.
              </p>
            </>
          )}
        </Resource>
      </Card>
      <Resource resource={r}>
        {(page) => (
          <>
            <div className="services-grid feedback">
              {page.items.map((h) => (
                <Card
                  key={h.id}
                  title={`${h.cards.length} cards`}
                  extra={<Status value={h.status} />}
                >
                  <p>
                    Agreed fee: {h.agreedFeeTotal} {h.currency}
                  </p>
                  <p>Storage period ends: {date(h.endsAt)}</p>
                  <p>
                    {h.overdue
                      ? "Storage period has ended. Contact the operator."
                      : h.contract.terms}
                  </p>
                  <ul>
                    {h.cards.map((c) => (
                      <li key={c.reference}>
                        {c.name} · {c.grade || statusText(c.outcome)}
                      </li>
                    ))}
                  </ul>
                  <Timeline
                    items={h.events.map((e) => ({
                      children: (
                        <>
                          {statusText(e.action)} · {date(e.createdAt)}
                          <p>{e.message}</p>
                        </>
                      ),
                    }))}
                  />
                  <WarehouseExtension holding={h} reload={r.reload} />
                  {transitions[h.status] && (
                    <Button
                      loading={a.busy}
                      onClick={() =>
                        Modal.confirm({
                          title: transitions[h.status][1],
                          content:
                            "Confirm this request reflects your actual intention or receipt. Custody is updated only through the platform process.",
                          onOk: async () => {
                            const saved = await a.run(() =>
                              api.changeStorage({
                                id: h.id,
                                expectedRevision: h.revision,
                                action: transitions[h.status][0],
                                clientReference: crypto.randomUUID(),
                                operationsConfirmed: true,
                              }),
                            );
                            if (!saved)
                              throw new Error("The request was not completed.");
                          },
                        })
                      }
                    >
                      {transitions[h.status][1]}
                    </Button>
                  )}
                </Card>
              ))}
            </div>
            {!page.items.length && <Empty description="No cards in storage." />}
            <PageButtons {...{ page, cursor, setCursor }} />
          </>
        )}
      </Resource>
      <Modal
        title="Review storage agreement"
        open={!!offer}
        footer={null}
        onCancel={() => setOffer()}
        destroyOnHidden
      >
        {offer && (
          <>
            <Feedback error={a.error} />
            <p>{offer.contract.terms}</p>
            <p>
              {offer.contract.initialDays} days · {offer.contract.initialFee}{" "}
              {offer.contract.currency}
            </p>
            <p>
              Daily rate: {offer.contract.dailyFee} {offer.contract.currency}
            </p>
            <Form
              onFinish={async () => {
                if (
                  await a.run(() =>
                    api.requestStorage({
                      submissionId: offer.submissionId,
                      expectedSubmissionRevision: offer.submissionRevision,
                      termsDigest: offer.termsDigest,
                      clientReference: reference,
                      operationsConfirmed: true,
                    }),
                  )
                )
                  setOffer();
              }}
            >
              <Consent />
              <Button type="primary" htmlType="submit" loading={a.busy}>
                Accept and request storage
              </Button>
            </Form>
          </>
        )}
      </Modal>
    </section>
  );
}
export function Auctions({ user, requireLogin }) {
  const [cursor, setCursor] = useState();
  const r = useResource(() => api.auctions({ beforeId: cursor }), [cursor]);
  return (
    <section className="market-section">
      <SectionTitle eyebrow="DISCOVER WHAT IS NEXT" title="Auction previews" />
      <Alert
        type="info"
        showIcon
        message="Approved previews only. Following does not place a bid, reserve inventory or hold funds."
      />
      <Resource resource={r}>
        {(page) => (
          <>
            <div className="services-grid feedback">
              {page.items.map((p) => (
                <a key={p.id} href={`#/auction-preview/${p.id}`}>
                  <Card
                    title={p.title}
                    cover={
                      <div className="auction-image">
                        <ProductImage product={p.product} />
                      </div>
                    }
                  >
                    <p>{p.store.name}</p>
                    <p>
                      {date(p.startsAt)} – {date(p.endsAt)}
                    </p>
                    <Status value={p.isDemo ? "DEMO" : p.source} />
                  </Card>
                </a>
              ))}
            </div>
            {!page.items.length && (
              <Empty description="No published previews." />
            )}
            <PageButtons {...{ page, cursor, setCursor }} />
          </>
        )}
      </Resource>
      {user ? <AuctionFollows /> : <SignInGate requireLogin={requireLogin} />}
    </section>
  );
}
function AuctionFollows() {
  const [cursor, setCursor] = useState();
  const r = useResource(() => api.follows({ beforeId: cursor }), [cursor]);
  const a = useAction(r.reload);
  return (
    <>
      <h3>Your followed previews</h3>
      <Feedback {...a} />
      <Resource resource={r}>
        {(page) => (
          <>
            <div className="services-grid">
              {page.items.map((f) => (
                <Card
                  key={f.id}
                  title={f.available ? f.preview?.title : "Preview unavailable"}
                >
                  {f.available && (
                    <a href={`#/auction-preview/${f.previewId}`}>
                      View preview
                    </a>
                  )}
                  <Button
                    disabled={a.busy}
                    onClick={() => a.run(() => api.unfollow(f.id))}
                  >
                    Unfollow
                  </Button>
                </Card>
              ))}
            </div>
            {!page.items.length && (
              <Empty description="No followed previews." />
            )}
            <PageButtons {...{ page, cursor, setCursor }} />
          </>
        )}
      </Resource>
    </>
  );
}
export function AuctionDetail({ id, user, requireLogin }) {
  const r = useResource(() => api.auction(id), [id]);
  const a = useAction();
  return (
    <section className="market-section">
      <a href="#/auction-previews">
        <MaterialIcon name="home" /> Auction previews
      </a>
      <Feedback {...a} />
      <Resource resource={r}>
        {(p) => (
          <>
            <SectionTitle eyebrow={p.store.name} title={p.title} />
            <div className="product-detail">
              <div className="detail-image">
                <ProductImage product={p.product} />
              </div>
              <div>
                <Status value={p.isDemo ? "DEMO" : p.source} />
                <h3>
                  {date(p.startsAt)} – {date(p.endsAt)}
                </h3>
                <strong className="service-price">
                  Starting price: {p.configuration.startingPrice} {p.currency}
                </strong>
                <p>
                  Increment: {p.configuration.bidIncrement} {p.currency}
                </p>
                {[
                  "participationTerms",
                  "feeNotice",
                  "cancellationRules",
                  "withdrawalRules",
                  "compensationRules",
                ].map((k) => (
                  <p key={k}>{p.configuration[k]}</p>
                ))}
                <Alert
                  type="info"
                  message="Preview only. No live bidding or verified financial guarantee."
                />
                <Button
                  className="feedback"
                  type="primary"
                  loading={a.busy}
                  onClick={() =>
                    user ? a.run(() => api.follow(id)) : requireLogin()
                  }
                  icon={<MaterialIcon name="favorite" />}
                >
                  Follow this preview
                </Button>
              </div>
            </div>
          </>
        )}
      </Resource>
    </section>
  );
}
export function Buying({ user, requireLogin }) {
  const [tab, setTab] = useState("public"),
    [cursor, setCursor] = useState(),
    [compose, setCompose] = useState(false),
    [reply, setReply] = useState(),
    [inbox, setInbox] = useState(),
    [reference, setReference] = useState(() => crypto.randomUUID());
  const r = useResource(
    () =>
      tab === "mine"
        ? api.myRequests({ beforeId: cursor })
        : tab === "proposals"
          ? api.myProposals({ beforeId: cursor })
          : api.requests({ beforeId: cursor }),
    [tab, cursor],
  );
  const a = useAction(r.reload);
  const seller = ["SELLER", "ADMIN"].includes(user?.role);
  return (
    <section className="market-section">
      <SectionTitle
        eyebrow="LET THE COLLECTION COME TO YOU"
        title="Wanted by collectors"
      >
        <Button
          type="primary"
          onClick={() => {
            if (!user) return requireLogin();
            setReference(crypto.randomUUID());
            setCompose(true);
          }}
        >
          Post a buying request <MaterialIcon name="add" />
        </Button>
      </SectionTitle>
      <p className="service-intro">
        Describe what you need. Proposals are private to the request owner and
        seller; they are not orders or reservations.
      </p>
      <Feedback {...a} />
      <Tabs
        activeKey={tab}
        onChange={(v) => {
          setTab(v);
          setCursor();
        }}
        items={[
          { key: "public", label: "Community requests" },
          ...(user
            ? [
                { key: "mine", label: "My requests" },
                ...(seller
                  ? [{ key: "proposals", label: "My proposals" }]
                  : []),
              ]
            : []),
        ]}
      />
      <Resource resource={r}>
        {(page) => (
          <>
            <div className="services-grid">
              {page.items.map((row) => (
                <Card
                  key={row.id}
                  title={row.title || "Your seller proposal"}
                  extra={<Status value={row.status} />}
                >
                  <p className="preserve-text">{row.body}</p>
                  <small>{date(row.createdAt)}</small>
                  {tab === "mine" ? (
                    <div className="service-links">
                      <Button onClick={() => setInbox(row.id)}>
                        View private proposals
                      </Button>
                      <Button
                        disabled={a.busy || row.status !== "OPEN"}
                        onClick={() =>
                          Modal.confirm({
                            title: "Close this request?",
                            content: "This cannot be reopened.",
                            onOk: async () => {
                              if (!(await a.run(() => api.closeRequest(row))))
                                throw Error("Could not close request.");
                            },
                          })
                        }
                      >
                        Close request
                      </Button>
                    </div>
                  ) : (
                    tab === "public" &&
                    seller &&
                    row.status === "OPEN" && (
                      <Button onClick={() => setReply(row)}>
                        Send private proposal
                      </Button>
                    )
                  )}
                </Card>
              ))}
            </div>
            {!page.items.length && (
              <Empty description="No requests or proposals on this page." />
            )}
            <PageButtons {...{ page, cursor, setCursor }} />
          </>
        )}
      </Resource>
      <Modal
        title="What are you looking for?"
        open={compose}
        footer={null}
        onCancel={() => setCompose(false)}
        destroyOnHidden
      >
        <Feedback error={a.error} />
        <Form
          autoComplete="off"
          layout="vertical"
          onFinish={async (v) => {
            if (
              await a.run(() =>
                api.publishRequest({ ...v, clientReference: reference }),
              )
            ) {
              setCompose(false);
              setTab("mine");
            }
          }}
        >
          <Form.Item name="title" label="Title" rules={[{ required: true }]}>
            <Input autoComplete="off" />
          </Form.Item>
          <Form.Item
            name="body"
            label="Item, condition and budget"
            rules={[{ required: true }]}
          >
            <Input.TextArea autoComplete="off" rows={5} />
          </Form.Item>
          <p>
            This request is public. Keep private contact and payment information
            out.
          </p>
          <Button type="primary" htmlType="submit" loading={a.busy}>
            Publish request
          </Button>
        </Form>
      </Modal>
      <Modal
        title="Private seller proposal"
        open={!!reply}
        footer={null}
        onCancel={() => setReply()}
        destroyOnHidden
      >
        <Feedback error={a.error} />
        <Form
          autoComplete="off"
          layout="vertical"
          onFinish={async (v) => {
            if (await a.run(() => api.propose({ ...v, requestId: reply.id })))
              setReply();
          }}
        >
          <Form.Item
            name="body"
            label="Your proposal"
            rules={[{ required: true }]}
          >
            <Input.TextArea autoComplete="off" rows={5} />
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={a.busy}>
            Send proposal
          </Button>
        </Form>
      </Modal>
      <Modal
        title="Private proposals"
        open={!!inbox}
        footer={null}
        onCancel={() => setInbox()}
        destroyOnHidden
      >
        {inbox && <ProposalInbox id={inbox} />}
      </Modal>
    </section>
  );
}
function ProposalInbox({ id }) {
  const [cursor, setCursor] = useState();
  const r = useResource(() => api.proposals(id, cursor), [id, cursor]);
  return (
    <Resource resource={r}>
      {(page) => (
        <>
          {page.items.length ? (
            page.items.map((v) => (
              <Card key={v.id} title={`Shop ${v.storeId}`}>
                <Status value={v.status} />
                <p className="preserve-text">{v.body}</p>
              </Card>
            ))
          ) : (
            <Empty description="No proposals received." />
          )}
          <PageButtons {...{ page, cursor, setCursor }} />
        </>
      )}
    </Resource>
  );
}
export function Favorites() {
  const [cursor, setCursor] = useState();
  const r = useResource(
    () => api.favorites({ beforeId: cursor, first: 24 }),
    [cursor],
  );
  const a = useAction(r.reload);
  return (
    <section className="market-section">
      <SectionTitle eyebrow="SAVE SOMETHING SPECIAL" title="Your favorites" />
      <Feedback {...a} />
      <Resource resource={r}>
        {(rows) => (
          <>
            <div className="product-grid">
              {rows.map((f) => (
                <div key={f.id}>
                  {f.product ? (
                    <ProductCard product={f.product} />
                  ) : (
                    <Card title="Item unavailable" />
                  )}
                  <Button
                    className="feedback"
                    disabled={a.busy}
                    onClick={() =>
                      a.run(() => api.saveFavorite(f.productId, false))
                    }
                  >
                    Remove favorite
                  </Button>
                </div>
              ))}
            </div>
            {!rows.length && (
              <Empty description="Save items from their product page to find them here." />
            )}
            <div className="pagination">
              {cursor && (
                <Button onClick={() => setCursor()}>First page</Button>
              )}
              {rows.length === 24 && (
                <Button onClick={() => setCursor(Number(rows.at(-1).id))}>
                  More favorites
                </Button>
              )}
            </div>
          </>
        )}
      </Resource>
    </section>
  );
}
export function Support() {
  const [cursor, setCursor] = useState(),
    [open, setOpen] = useState(false),
    [detail, setDetail] = useState(),
    [reference, setReference] = useState(() => crypto.randomUUID());
  const r = useResource(() => api.cases({ beforeId: cursor }), [cursor]);
  const subs = useResource(() => api.submissions({}));
  const a = useAction(r.reload);
  return (
    <section className="market-section">
      <SectionTitle eyebrow="HERE TO HELP" title="Support center">
        <Button
          type="primary"
          onClick={() => {
            setReference(crypto.randomUUID());
            setOpen(true);
          }}
        >
          Open a grading inquiry
        </Button>
      </SectionTitle>
      <div className="services-grid">
        <Card title="Order help">
          <p>
            For delivery, cancellation or item concerns, open your order and
            choose Get help.
          </p>
          <a href="#/orders">
            Go to orders <MaterialIcon name="search" />
          </a>
        </Card>
        <Card title="Storage help">
          <p>
            Review custody and request withdrawal from your stored collection.
          </p>
          <a href="#/warehouse">
            View storage <MaterialIcon name="inventory_2" />
          </a>
        </Card>
      </div>
      <Feedback {...a} />
      <h3>Your grading inquiries</h3>
      <Resource resource={r}>
        {(page) => (
          <>
            <Table
              rowKey="id"
              pagination={false}
              dataSource={page.items}
              columns={[
                { title: "Concern", dataIndex: "kind", render: statusText },
                {
                  title: "Status",
                  dataIndex: "status",
                  render: (v) => <Status value={v} />,
                },
                {
                  title: "Next update",
                  dataIndex: "nextUpdateAt",
                  render: date,
                },
                {
                  title: "Details",
                  render: (_, v) => (
                    <Button onClick={() => setDetail(v.id)}>
                      Open inquiry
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
        title="Open grading inquiry"
        open={open}
        footer={null}
        onCancel={() => setOpen(false)}
        destroyOnHidden
      >
        <Feedback error={a.error} />
        <Form
          autoComplete="off"
          layout="vertical"
          onFinish={async (v) => {
            if (
              await a.run(() =>
                api.openCase({ ...v, clientReference: reference }),
              )
            )
              setOpen(false);
          }}
        >
          <Form.Item
            name="submissionId"
            label="Your submission"
            rules={[{ required: true }]}
          >
            <Select
              loading={subs.loading}
              options={subs.data?.items.map((s) => ({
                value: s.id,
                label: `${s.packageCode} · ${s.id}`,
              }))}
            />
          </Form.Item>
          {subs.error && <Feedback error={subs.error} />}
          <Form.Item name="kind" label="Concern" rules={[{ required: true }]}>
            <Select
              options={[
                { value: "DELAYED", label: "Delay" },
                { value: "MISSING", label: "Possible loss" },
              ]}
            />
          </Form.Item>
          <Form.Item
            name="details"
            label="What happened?"
            rules={[{ required: true }]}
          >
            <Input.TextArea autoComplete="off" rows={5} />
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={a.busy}>
            Send inquiry
          </Button>
        </Form>
      </Modal>
      <Modal
        title="Grading inquiry"
        open={!!detail}
        onCancel={() => setDetail()}
        footer={null}
        destroyOnHidden
      >
        {detail && <CaseDetail id={detail} />}
      </Modal>
    </section>
  );
}
function CaseDetail({ id }) {
  const r = useResource(() => api.caseDetail(id), [id]);
  const [cursor, setCursor] = useState();
  const history = useResource(() => api.caseHistory(id, cursor), [id, cursor]);
  const a = useAction(() => {
    r.reload();
    history.reload();
  });
  return (
    <>
      <Feedback {...a} />
      <Resource resource={r}>
        {(c) => (
          <>
            <Status value={c.status} />
            <p className="preserve-text">{c.details}</p>
            <p>Next update: {date(c.nextUpdateAt)}</p>
            {["OPEN", "IN_REVIEW"].includes(c.status) && (
              <Form
                key={c.revision}
                layout="vertical"
                autoComplete="off"
                onFinish={(v) =>
                  a.run(() =>
                    api.caseMessage({
                      id: c.id,
                      expectedRevision: c.revision,
                      message: v.message,
                    }),
                  )
                }
              >
                <Form.Item
                  name="message"
                  label="Add a private message"
                  rules={[{ required: true }]}
                >
                  <Input.TextArea autoComplete="off" rows={3} />
                </Form.Item>
                <Button type="primary" htmlType="submit" loading={a.busy}>
                  Send message
                </Button>
                <Button
                  disabled={a.busy}
                  onClick={() =>
                    Modal.confirm({
                      title: "Withdraw this inquiry?",
                      content:
                        "The inquiry will close. This does not alter your shipment or grading result.",
                      onOk: async () => {
                        if (
                          !(await a.run(() =>
                            api.withdrawCase({
                              id: c.id,
                              expectedRevision: c.revision,
                            }),
                          ))
                        )
                          throw Error("Inquiry was not withdrawn.");
                      },
                    })
                  }
                >
                  Withdraw inquiry
                </Button>
              </Form>
            )}
          </>
        )}
      </Resource>
      <Resource resource={history}>
        {(page) => (
          <>
            <Timeline
              items={page.items.map((e) => ({
                children: (
                  <>
                    <b>
                      {statusText(e.status)} · {date(e.createdAt)}
                    </b>
                    <p>{e.message}</p>
                  </>
                ),
              }))}
            />
            <PageButtons {...{ page, cursor, setCursor }} />
          </>
        )}
      </Resource>
    </>
  );
}
