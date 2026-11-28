[Navigation](../NAVIGATION.md)

# Fuzcake account identities

## The account in this collection

A **fuzcake account** is a personal identity registered with an email address and password in a deployment using the fuzcake profile. Its description is in [catalog/account-types.json](catalog/account-types.json). All 200 fictional [personas](catalog/personas.json) reference the stable account type `fuzcake-account`. Their names, addresses and account references are fictional; they are not accounts issued by an external identity service.

Customer, Seller and Admin describe permissions on a particular platform. They are not competing account identities. A seller or administrator still uses the same personal account for their customer space. The account type never grants a role, approves a seller, creates a wallet, verifies contact details or accepts policies. Runtime provisioning and transactions remain the responsibility of the consuming application.

The descriptor includes its own description, registration method, required email, current identity scope, current federation status and extension direction. `current_identity_scope` is `one-platform-installation`; `current_federation_status` is `not-implemented`. These fields explain what the collection means. Editing a descriptive JSON record does not enable authentication or change server permissions.

## A reusable boundary for other platforms

The identity may later be offered through a separately operated account service for platforms developed by rango-udi. Keep the account service separate from a marketplace's store, order, wallet, inventory and administrative rules. A consuming platform decides membership and permissions locally; permission on one platform is not permission on another.

A shared sign-in implementation must identify an external person by a configured trusted issuer and its opaque subject, rather than their email, display name or a local database number copied from another installation. Equal email addresses are not permission to join accounts. Linking existing accounts requires an explicit choice and proof of ownership. Each platform must present its own policies and obtain its own required agreement.

Use an established protocol and maintained implementation, such as OpenID Connect, when adding shared sign-in. Configure each application and its exact callbacks independently. Do not copy passwords, session cookies, access tokens or administrator rights between installations to simulate single sign-on. The current collection does not provide a live issuer, key, endpoint, federation client, or account-linking API.

## Runtime consumption in fuzzy-pancake

With fuzcake enabled, public registration requires an email and creates a Customer through the platform's existing account service. Username or a saved phone number may still be used as an alternative sign-in identifier according to the supported local methods; the registration email is required. The profile reports the label `fuzcake account` without adding a fourth role.

Prepared personas retain their IDs, passwords, roles, stores and wallet bindings on setup reruns. A newly registered person does not become one of those personas or receive their opening credit. Reading this account description does not create an account, consent, contact verification or an external identity binding. Without the fuzcake profile, fuzzy-pancake keeps its ordinary configurable account registration and a generic platform-account label.

See [the account contract](../documents/modules/ACCOUNTS.md) and [the identity boundary](../documents/modules/PLATFORM_ACCOUNT_IDENTITY.md) for implementation details and the distinction between local identity and optional federation.

## Rights and reuse

The original descriptor and fictional persona annotations belong to rango-udi and are covered by the collection's [CC BY 4.0 license](LICENSE) and [attribution](ATTRIBUTION.md). Keep credit and describe changes when adapting them. This license does not grant access to a running account service or a person's data. Third-party authentication software, icons, fonts and any future identity provider retain their own terms.

[Navigation](../NAVIGATION.md)
