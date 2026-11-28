// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import { sessionRequest, SessionFailure } from "./session";
export async function graphql(query, variables = {}) {
  const value = await sessionRequest("/graphql/", { query, variables });
  if (value.errors || !value.data) {
    const beforeExecution = new Set([
      "PARAMETER_UNKNOWN",
      "PARAMETER_TYPE",
      "VALIDATION_REQUIRED",
      "GRAPHQL_PARSE_FAILED",
      "GRAPHQL_VALIDATION_FAILED",
    ]);
    const uncertain =
      query.trim().startsWith("mutation") &&
      (!Array.isArray(value.errors) ||
        !value.errors.length ||
        !value.errors.every((e) => beforeExecution.has(e.extensions?.code)));
    throw new SessionFailure(
      "Account services are temporarily unavailable. Please try again.",
      0,
      uncertain,
    );
  }
  return value.data;
}
function result(value, key) {
  const data = value[key];
  if (!data || typeof data.ok !== "boolean")
    throw new SessionFailure(
      "We couldn’t confirm the result. Check your account before continuing.",
      0,
      true,
    );
  if (!data.ok) {
    const issue = data.errors?.[0];
    const failure = new SessionFailure(
      issue?.code === "AUTH_FORBIDDEN" && key === "login"
        ? "Verify the contact details required by your marketplace before signing in."
        : typeof issue?.message === "string"
          ? issue.message
          : "Check your details and try again.",
    );
    failure.code = issue?.code;
    failure.field = issue?.field;
    failure.legalChanged = issue?.params?.legalChanged === true;
    throw failure;
  }
  if (
    !data.user ||
    typeof data.user.id !== "string" ||
    typeof data.user.displayName !== "string" ||
    !["CUSTOMER", "SELLER", "ADMIN"].includes(data.user.role) ||
    (key === "register" && data.user.role !== "CUSTOMER")
  )
    throw new SessionFailure(
      "We couldn’t confirm the account result. Check by signing in before continuing.",
      0,
      true,
    );
  return data;
}
export async function registrationRules() {
  const value = (
    await graphql(
      "{publicConfig{accountLabel displayName{minLength maxLength} username{minLength maxLength} password{minLength maxLength} usernameGuidance registration{emailRequired emailEnabled phoneEnabled phoneRequired emailVerificationRequired phoneVerificationRequired}}}",
    )
  ).publicConfig;
  if (
    !value ||
    !["displayName", "username", "password"].every(
      (k) =>
        Number.isInteger(value[k]?.minLength) &&
        Number.isInteger(value[k]?.maxLength) &&
        value[k].minLength > 0 &&
        value[k].maxLength >= value[k].minLength,
    ) ||
    typeof value.accountLabel !== "string" ||
    typeof value.usernameGuidance !== "string" ||
    ![
      "emailRequired",
      "emailEnabled",
      "phoneEnabled",
      "phoneRequired",
      "emailVerificationRequired",
      "phoneVerificationRequired",
    ].every((k) => typeof value.registration?.[k] === "boolean")
  )
    throw new SessionFailure(
      "Registration details are unavailable. Please try again later.",
    );
  return value;
}
export async function createAccount(values, publicationId) {
  const value = await graphql(
    "mutation CreateCustomer($username:String!,$name:String!,$password:String!,$email:String,$phone:String,$terms:Boolean!,$privacy:Boolean!,$publication:UUID!){register(username:$username,displayName:$name,password:$password,email:$email,phoneNumber:$phone,acceptTerms:$terms,acceptPrivacy:$privacy,legalPublicationId:$publication){ok user{id displayName username role emailVerified phoneVerified} errors{code field message params}}}",
    {
      username: values.username,
      name: values.displayName,
      password: values.password,
      email: values.email.trim() || null,
      phone: values.phone.trim() || null,
      terms: values.terms,
      privacy: values.privacy,
      publication: publicationId,
    },
  );
  return result(value, "register").user;
}
export async function loginAccount(identifier, password) {
  const data = await graphql(
    "mutation SignInCustomer($identifier:String!,$password:String!){login(identifier:$identifier,password:$password){ok user{id displayName role username} errors{code field message}}}",
    { identifier, password },
  );
  return result(data, "login").user;
}
export const currentAccount = async () =>
  (await graphql("{me{id displayName role username}}")).me;
export const logoutAccount = () =>
  graphql("mutation SignOutCustomer{logout{ok}}");

/** Commands intentionally return no account or proof; check the explicit result. */
async function accountCommand(query, variables, key) {
  const data = (await graphql(query, variables))[key];
  if (!data || typeof data.ok !== "boolean")
    throw new SessionFailure(
      "We couldn’t confirm this request. Check before sending another request.",
      0,
      true,
    );
  if (!data.ok) {
    const issue = data.errors?.[0];
    const failure = new SessionFailure(
      typeof issue?.message === "string"
        ? issue.message
        : "Check your details and try again.",
    );
    failure.code = issue?.code;
    failure.field = issue?.field;
    throw failure;
  }
}
export const sendVerificationCode = (identifier, password) =>
  accountCommand(
    "mutation SendSignInVerification($identifier:String!,$password:String!){requestSignInEmailVerification(identifier:$identifier,password:$password){ok errors{code field message}}}",
    { identifier, password },
    "requestSignInEmailVerification",
  );
export const confirmVerificationCode = (identifier, password, token) =>
  accountCommand(
    "mutation ConfirmSignInVerification($identifier:String!,$password:String!,$token:String!){confirmSignInEmailVerification(identifier:$identifier,password:$password,token:$token){ok errors{code field message}}}",
    { identifier, password, token },
    "confirmSignInEmailVerification",
  );
export const sendPasswordRecovery = (email) =>
  accountCommand(
    "mutation SendRecovery($email:String!){requestPasswordRecovery(email:$email){ok errors{code field message}}}",
    { email },
    "requestPasswordRecovery",
  );
export const resetAccountPassword = (token, newPassword) =>
  accountCommand(
    "mutation RecoverAccount($token:String!,$password:String!){resetPassword(token:$token,newPassword:$password){ok errors{code field message}}}",
    { token, password: newPassword },
    "resetPassword",
  );
export const changeAccountPassword = (
  currentPassword,
  newPassword,
  expectedAccountId,
) =>
  accountCommand(
    "mutation ChangeAccountPassword($current:String!,$replacement:String!,$owner:ID!){changePassword(currentPassword:$current,newPassword:$replacement,expectedAccountId:$owner){ok errors{code field message}}}",
    {
      current: currentPassword,
      replacement: newPassword,
      owner: expectedAccountId,
    },
    "changePassword",
  );
