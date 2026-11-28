// Copyright (C) 2026 cxtra contributors. SPDX-License-Identifier: AGPL-3.0-only
import React, { useEffect, useRef, useState } from "react";
import {
  Alert,
  Badge,
  Button,
  Card,
  Checkbox,
  Empty,
  Form,
  Input,
  Select,
  Switch,
  Tabs,
} from "antd";
import MaterialIcon from "../MaterialIcon";
import * as api from "../api/marketplace/notifications";
import { myShop } from "../api/marketplace/seller";
import {
  Feedback,
  Resource,
  SectionTitle,
  navigate,
  useResource,
} from "./shared";
const icons = {
  ORDERS: "local_shipping",
  SELLER_NEWS: "storefront",
  AUCTIONS: "gavel",
  PRODUCTS: "favorite",
  ACCOUNT: "person",
};
function usePolling(r) {
  const latest = useRef(r);
  latest.current = r;
  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState !== "hidden" && !latest.current.loading)
        latest.current.reload();
    };
    const id = setInterval(refresh, 15000);
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    window.addEventListener("cxtra:notifications-changed", refresh);
    return () => {
      clearInterval(id);
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
      window.removeEventListener("cxtra:notifications-changed", refresh);
    };
  }, []);
}
export function NotificationBell() {
  const r = useResource(api.summary);
  usePolling(r);
  const count = r.data?.unreadCount || 0;
  return (
    <a
      href="#/notifications"
      className="notification-bell"
      aria-label={`Notifications (${count} unread)`}
      title={
        r.error
          ? "Notification count is temporarily unavailable"
          : "Notification center"
      }
    >
      <Badge count={count} size="small" color="#254e40">
        <MaterialIcon name="notifications" />
      </Badge>
      <span className="notifications-label">Notifications</span>
    </a>
  );
}
export function FollowButton({
  user,
  requireLogin,
  kind,
  objectId,
  label = "updates",
}) {
  const r = useResource(
    () => (user ? api.followed(kind, objectId) : Promise.resolve(false)),
    [user?.id, kind, objectId],
  );
  const [busy, setBusy] = useState(false),
    [error, setError] = useState();
  return (
    <div className="follow-control">
      <Button
        aria-pressed={!!r.data}
        loading={busy}
        disabled={!!user && r.loading}
        icon={<MaterialIcon name={r.data ? "check_circle" : "add"} />}
        onClick={async () => {
          if (!user) return requireLogin();
          setBusy(true);
          setError();
          try {
            await api.follow(kind, objectId, !r.data);
            r.update(!r.data);
            api.changed();
          } catch (e) {
            setError(e);
          } finally {
            setBusy(false);
          }
        }}
      >
        {r.data ? `Following ${label}` : `Follow ${label}`}
      </Button>
      <Feedback error={error || r.error} />
    </div>
  );
}
export default function NotificationCenter({ user }) {
  const [tab, setTab] = useState("inbox");
  return (
    <section className="market-section notification-center">
      <SectionTitle eyebrow="YOUR UPDATES" title="Notification center" />
      <p className="muted">
        Updates for your orders, shops, auctions and saved products. Your inbox
        is private to this account.
      </p>
      <Tabs
        activeKey={tab}
        onChange={setTab}
        destroyOnHidden
        items={[
          { key: "inbox", label: "Inbox", children: <NotificationInbox /> },
          { key: "following", label: "Following", children: <Following /> },
          {
            key: "preferences",
            label: "Preferences",
            children: <Preferences />,
          },
          ...(["SELLER", "ADMIN"].includes(user.role)
            ? [
                {
                  key: "shop-news",
                  label: "Publish shop news",
                  children: <PublishShopNews />,
                },
              ]
            : []),
        ]}
      />
    </section>
  );
}
function NotificationInbox() {
  const [category, setCategory] = useState(),
    [unreadOnly, setUnread] = useState(false),
    [sort, setSort] = useState("NEWEST"),
    [after, setAfter] = useState(),
    [busy, setBusy] = useState(false),
    [error, setError] = useState();
  const r = useResource(
    () => api.inbox({ category, unreadOnly, sort, after }),
    [category, unreadOnly, sort, after],
  );
  const counts = useResource(api.summary);
  usePolling(r);
  usePolling(counts);
  function filter(setter, value) {
    setter(value);
    setAfter();
  }
  async function action(work) {
    setBusy(true);
    setError();
    try {
      await work();
      setAfter();
      r.reload();
      counts.reload();
      api.changed();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  const categories = counts.data?.categories || [];
  return (
    <>
      <div className="notification-filters">
        <Select
          aria-label="Notification category"
          allowClear
          placeholder="All categories"
          value={category}
          onChange={(v) => filter(setCategory, v)}
          options={categories.map((c) => ({
            value: c.id,
            label: `${c.label} (${c.unreadCount} unread)`,
          }))}
        />
        <Select
          aria-label="Sort notifications"
          value={sort}
          onChange={(v) => filter(setSort, v)}
          options={[
            { value: "NEWEST", label: "Newest first" },
            { value: "OLDEST", label: "Oldest first" },
            { value: "UNREAD_FIRST", label: "Unread first" },
          ]}
        />
        <Checkbox
          checked={unreadOnly}
          onChange={(e) => filter(setUnread, e.target.checked)}
        >
          Unread only
        </Checkbox>
        <Button
          onClick={() => {
            setAfter();
            r.reload();
            counts.reload();
          }}
        >
          Latest notifications
        </Button>
        <Button
          disabled={busy || !r.data?.latestId}
          onClick={() => action(() => api.markAll(r.data.latestId, category))}
        >
          Mark {category ? "category" : "all"} as read
        </Button>
      </div>
      <Feedback error={error || counts.error} />
      <Resource resource={r}>
        {(page) => (
          <>
            <div className="notification-list" aria-live="polite">
              {page.items.map((n) => (
                <article
                  key={n.id}
                  className={`notification-item ${n.readAt ? "" : "unread"}`}
                >
                  <span className="notification-symbol">
                    <MaterialIcon name={icons[n.category] || "notifications"} />
                  </span>
                  <div className="notification-copy">
                    <div className="notification-meta">
                      <span>
                        {categories.find((c) => c.id === n.category)?.label ||
                          n.category}
                      </span>
                      <time dateTime={n.createdAt}>
                        {new Date(n.createdAt).toLocaleString()}
                      </time>
                      {!n.readAt && (
                        <span className="unread-dot" aria-label="Unread" />
                      )}
                    </div>
                    <a
                      href={`#${n.target}`}
                      onClick={(e) => {
                        e.preventDefault();
                        action(async () => {
                          if (!n.readAt) await api.markRead(n.id);
                          navigate(n.target);
                        });
                      }}
                    >
                      <h3>{n.title}</h3>
                    </a>
                    <p>{n.body}</p>
                  </div>
                  <Button
                    disabled={busy}
                    type="text"
                    onClick={() => action(() => api.markRead(n.id, !n.readAt))}
                  >
                    {n.readAt ? "Mark unread" : "Mark read"}
                  </Button>
                </article>
              ))}
            </div>
            {!page.items.length && (
              <Empty description="No notifications match these filters." />
            )}
            <div className="pagination">
              {after && <Button onClick={() => setAfter()}>First page</Button>}
              {page.hasNextPage && (
                <Button onClick={() => setAfter(page.endCursor)}>
                  More notifications
                </Button>
              )}
            </div>
          </>
        )}
      </Resource>
    </>
  );
}
function Following() {
  const [kind, setKind] = useState(),
    [beforeId, setBefore] = useState(),
    [error, setError] = useState(),
    [busy, setBusy] = useState(false);
  const r = useResource(
    () => api.subscriptions({ kind, beforeId }),
    [kind, beforeId],
  );
  return (
    <>
      <p>
        Favorites also receive product updates. Participation in an auction
        still receives auction updates after unfollowing; use Preferences to
        mute a category. Manage saved products in{" "}
        <a href="#/favorites">Favorites</a>.
      </p>
      <Select
        allowClear
        aria-label="Following type"
        placeholder="All types"
        value={kind}
        onChange={(v) => {
          setKind(v);
          setBefore();
        }}
        style={{ minWidth: 220 }}
        options={["STORE", "PRODUCT", "AUCTION", "PREVIEW"].map((value) => ({
          value,
          label: {
            STORE: "Shops",
            PRODUCT: "Products",
            AUCTION: "Auctions",
            PREVIEW: "Auction previews",
          }[value],
        }))}
      />
      <Feedback error={error} />
      <Resource resource={r}>
        {(page) => (
          <>
            <div className="notification-following">
              {page.items.map((s) => (
                <Card key={s.id}>
                  <a href={`#${s.target}`}>{s.label}</a>
                  <p className="muted">{s.kind}</p>
                  <Button
                    disabled={busy}
                    onClick={async () => {
                      setBusy(true);
                      setError();
                      try {
                        await api.follow(s.kind, s.objectId, false);
                        r.reload();
                        api.changed();
                      } catch (e) {
                        setError(e);
                      } finally {
                        setBusy(false);
                      }
                    }}
                  >
                    Unfollow
                  </Button>
                </Card>
              ))}
            </div>
            {!page.items.length && (
              <Empty description="Follow shops, products and auctions to see them here." />
            )}
            <div className="pagination">
              {beforeId && (
                <Button onClick={() => setBefore()}>First page</Button>
              )}
              {page.hasNextPage && (
                <Button onClick={() => setBefore(page.endId)}>
                  More follows
                </Button>
              )}
            </div>
          </>
        )}
      </Resource>
    </>
  );
}
function Preferences() {
  const r = useResource(api.summary),
    [busy, setBusy] = useState(false),
    [error, setError] = useState();
  return (
    <>
      <p>
        These switches control future in-app delivery. Existing notifications
        stay in your inbox.
      </p>
      <Feedback error={error} />
      <Resource resource={r}>
        {(data) => (
          <div className="notification-preferences">
            {data.categories.map((c) => (
              <Card key={c.id}>
                <div>
                  <h3>{c.label}</h3>
                  <p>{c.description}</p>
                </div>
                <Switch
                  aria-label={`Receive ${c.label}`}
                  checked={c.enabled}
                  disabled={busy}
                  onChange={async (enabled) => {
                    setBusy(true);
                    setError();
                    try {
                      await api.preference(c.id, enabled);
                      r.reload();
                      api.changed();
                    } catch (e) {
                      setError(e);
                    } finally {
                      setBusy(false);
                    }
                  }}
                />
              </Card>
            ))}
          </div>
        )}
      </Resource>
    </>
  );
}
export function StoreNewsFeed({ storeId, canManage = false }) {
  const [beforeId, setBefore] = useState(),
    [error, setError] = useState();
  const r = useResource(
    () => api.news({ storeId, beforeId }),
    [storeId, beforeId],
  );
  return (
    <div className="shop-news">
      <h2>Shop news</h2>
      <Feedback error={error} />
      <Resource resource={r}>
        {(page) => (
          <>
            <div className="services-grid">
              {page.items.map((n) => (
                <Card key={n.id} title={n.title}>
                  <time>{new Date(n.createdAt).toLocaleString()}</time>
                  <p className="preserve-text">{n.body}</p>
                  {canManage && (
                    <Button
                      onClick={async () => {
                        try {
                          await api.withdrawNews(n.id);
                          r.reload();
                        } catch (e) {
                          setError(e);
                        }
                      }}
                    >
                      Withdraw update
                    </Button>
                  )}
                </Card>
              ))}
            </div>
            {!page.items.length && <p className="muted">No shop news yet.</p>}
            <div className="pagination">
              {beforeId && (
                <Button onClick={() => setBefore()}>First page</Button>
              )}
              {page.hasNextPage && (
                <Button onClick={() => setBefore(page.endId)}>
                  More shop news
                </Button>
              )}
            </div>
          </>
        )}
      </Resource>
    </div>
  );
}
function PublishShopNews() {
  const shop = useResource(myShop),
    [error, setError] = useState(),
    [success, setSuccess] = useState(""),
    [busy, setBusy] = useState(false),
    [pending, setPending] = useState(),
    [version, setVersion] = useState(0);
  const [form] = Form.useForm();
  async function send(payload) {
    setBusy(true);
    setError();
    try {
      const result = await api.publishNews(payload);
      setPending();
      form.resetFields();
      setSuccess(
        result.news?.published === false
          ? "This update was withdrawn. It has not been republished."
          : result.changed === false
            ? "Existing shop update confirmed. No duplicate announcement was sent."
            : "Shop update published. Notification delivery to followers is queued.",
      );
      setVersion((v) => v + 1);
    } catch (e) {
      setError(e);
      if (e.definitive) setPending();
      else setPending(payload);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Resource resource={shop}>
      {(s) => (
        <>
          <p>
            Updates are public on your shop. Followers who enabled Shop news
            will receive an in-app update.
          </p>
          <Feedback error={error} success={success} />
          {pending ? (
            <Alert
              type="warning"
              message="Check the publishing outcome before submitting again"
              action={
                <Button disabled={busy} onClick={() => send(pending)}>
                  Check / replay publish
                </Button>
              }
            />
          ) : (
            <Form
              form={form}
              autoComplete="off"
              layout="vertical"
              onFinish={(v) =>
                send({ ...v, clientReference: crypto.randomUUID() })
              }
            >
              <Form.Item
                name="title"
                label="Update title"
                rules={[{ required: true, max: 200 }]}
              >
                <Input autoComplete="off" />
              </Form.Item>
              <Form.Item
                name="body"
                label="Shop update"
                rules={[{ required: true, max: 5000 }]}
              >
                <Input.TextArea autoComplete="off" rows={5} />
              </Form.Item>
              <Button
                htmlType="submit"
                type="primary"
                disabled={!s.isActive || s.isSuspended}
                loading={busy}
              >
                Publish shop update
              </Button>
            </Form>
          )}
          <StoreNewsFeed key={version} storeId={s.id} canManage />
        </>
      )}
    </Resource>
  );
}
