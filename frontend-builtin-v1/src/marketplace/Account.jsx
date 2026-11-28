// Copyright (C) 2026 cxtra contributors.
import MaterialIcon from "../MaterialIcon";
// SPDX-License-Identifier: AGPL-3.0-only
import React, { useState, useEffect } from "react";
import { Alert, Button, Card, Checkbox, Form, Input, Modal, Empty, Tag } from "antd";
import * as api from "../api/marketplace/account";
import { useResource, Resource, Feedback, SectionTitle } from "./shared";
export function AuthModal({ open, close, signedIn, initialMode="login" }) {
  const [mode, setMode] = useState(initialMode);
  useEffect(()=>{if(open)setMode(initialMode);},[open,initialMode]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState();
  const [notice, setNotice] = useState("");
  const [form] = Form.useForm();
  async function submit(v) {
    setBusy(true);
    setError();
    try {
      if (mode === "login") {
        const result = await api.signIn(v);
        signedIn(result.user);
        form.resetFields();
        close();
      } else {
        await api.register(v);
        setMode("login");
        form.resetFields();
        setNotice(
          "Your account was created. Sign in to continue. Verification requirements still apply.",
        );
      }
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      title={
        mode === "login" ? "Welcome back" : "Start your next chapter"
      }
      open={open}
      onCancel={() => {
        form.resetFields();
        setError();
        close();
      }}
      footer={null}
      destroyOnHidden
    >
      <p className="muted">A little curiosity. A great collection.</p>
      <Feedback error={error} success={notice} />
      <Form
        autoComplete="off"
        form={form}
        layout="vertical"
        onFinish={submit}
        initialValues={{ rememberMe: false }}
      >
        {mode === "register" && (
          <>
            <Form.Item
              name="displayName"
              label="Your name"
              rules={[{ required: true }]}
            >
              <Input autoComplete="off" />
            </Form.Item>
            <Form.Item
              name="username"
              label="Username"
              rules={[{ required: true }]}
            >
              <Input autoComplete="off" />
            </Form.Item>
            <Form.Item
              name="email"
              label="Email"
              rules={[{ type: "email", required: true }]}
            >
              <Input autoComplete="off" />
            </Form.Item>
          </>
        )}
        {mode === "login" && (
          <Form.Item
            name="identifier"
            label="Username or email"
            rules={[{ required: true }]}
          >
            <Input autoComplete="off" />
          </Form.Item>
        )}
        <Form.Item
          name="password"
          label="Password"
          rules={[{ required: true }]}
        >
          <Input.Password autoComplete="new-password" />
        </Form.Item>
        {mode === "login" ? (
          <Form.Item name="rememberMe" valuePropName="checked">
            <Checkbox>Keep me signed in</Checkbox>
          </Form.Item>
        ) : (
          <>
            <Form.Item
              name="acceptTerms"
              valuePropName="checked"
              rules={[
                {
                  validator: (_, v) =>
                    v
                      ? Promise.resolve()
                      : Promise.reject(Error("Please accept the terms.")),
                },
              ]}
            >
              <Checkbox>I accept the terms of service.</Checkbox>
            </Form.Item>
            <Form.Item
              name="acceptPrivacy"
              valuePropName="checked"
              rules={[
                {
                  validator: (_, v) =>
                    v
                      ? Promise.resolve()
                      : Promise.reject(
                          Error("Please accept the privacy policy."),
                        ),
                },
              ]}
            >
              <Checkbox>I accept the privacy policy.</Checkbox>
            </Form.Item>
          </>
        )}
        <Button
          block
          size="large"
          type="primary"
          htmlType="submit"
          loading={busy}
        >
          {mode === "login" ? "Sign in" : "Create account"}
        </Button>
      </Form>
      <Button
        type="link"
        block
        onClick={() => {
          setMode(mode === "login" ? "register" : "login");
          form.resetFields();
          setError();
        }}
      >
        {mode === "login"
          ? "New here? Create an account"
          : "Already have an account? Sign in"}
      </Button>
    </Modal>
  );
}
export function Account({ user }) {
  const r = useResource(api.listAddresses);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState();
  return (
    <section className="market-section">
      <SectionTitle
        eyebrow="YOUR ACCOUNT"
        title={`Hello, ${user.displayName || user.username}`}
      />
      <Feedback error={error} />
      <div className="account-layout">
        <Card title="Your profile">
          <p>
            <b>{user.displayName}</b>
          </p>
          <p>@{user.username}</p>
          <p>{user.email || "No email saved"}</p>
          <p>{user.phoneNumber || "No phone saved"}</p>
          <a href="#/orders">
            View your orders <MaterialIcon name="search" />
          </a>
        </Card>
        <Card
          title="Address book"
          extra={<Button onClick={() => setOpen(true)}>Add address</Button>}
        >
          <Resource resource={r}>
            {(addresses) =>
              addresses.length ? (
                <div className="address-grid">
                  {addresses.map((a) => (
                    <article key={a.id}>
                      <b>{a.label || a.recipient}</b>
                      {a.isDefault ? <Tag color="green">Default address</Tag> : (
                        <Button loading={busy} onClick={async () => {
                          setBusy(true); setError();
                          try { await api.saveAddress({id: Number(a.id), input: {isDefault: true}}); r.reload(); }
                          catch (e) { setError(e); }
                          finally { setBusy(false); }
                        }}>Set as default</Button>
                      )}
                      <p>
                        {a.recipient} · {a.phoneNumber}
                      </p>
                      <p>
                        {a.streetLine1}, {a.city}, {a.country}
                      </p>
                    </article>
                  ))}
                </div>
              ) : (
                <Empty description="Add an address to make checkout easier." />
              )
            }
          </Resource>
        </Card>
      </div>
      <Modal
        open={open}
        title="New address"
        onCancel={() => setOpen(false)}
        footer={null}
      >
        <Feedback error={error} />
        <Form
          autoComplete="off"
          layout="vertical"
          initialValues={{ country: "VN" }}
          onFinish={async (values) => {
            setBusy(true);
            setError();
            try {
              await api.saveAddress({ input: values });
              setOpen(false);
              r.reload();
            } catch (e) {
              setError(e);
            } finally {
              setBusy(false);
            }
          }}
        >
          {[
            ["label", "Address label"],
            ["recipient", "Recipient"],
            ["phoneNumber", "Phone number"],
            ["streetLine1", "Street address"],
            ["streetLine2", "Apartment / suite (optional)"],
            ["city", "City"],
            ["district", "District"],
            ["region", "Region"],
            ["postalCode", "Postal code"],
            ["country", "Country code"],
          ].map(([name, label]) => (
            <Form.Item
              key={name}
              name={name}
              label={label}
              rules={
                ["recipient", "streetLine1", "city", "country"].includes(name)
                  ? [{ required: true }]
                  : []
              }
            >
              <Input autoComplete="off" />
            </Form.Item>
          ))}
          <Form.Item name="isDefault" valuePropName="checked">
            <Checkbox>Use as my default address</Checkbox>
          </Form.Item>
          <Button htmlType="submit" type="primary" loading={busy}>
            Save address
          </Button>
        </Form>
      </Modal>
    </section>
  );
}
