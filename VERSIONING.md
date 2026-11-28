[Navigation](NAVIGATION.md)

# Project version numbers

## Meaning of each number

The project uses three numbers, beginning with `1.0.0`. The root [VERSION](VERSION) file records the current source version. Use the same version for project-owned package metadata and documentation issued with that source change. A version identifies the source; it does not certify that every platform feature is complete or that the software is ready for production.

| Change in a completed batch | Number to increase | Example |
|---|---|---|
| Add a new functional capability | First number; reset the other two to zero | `1.4.2` to `2.0.0` |
| Add a small feature or update an existing feature | Second number; reset the last number to zero | `1.4.2` to `1.5.0` |
| Correct a defect without adding a capability | Last number | `1.4.2` to `1.4.3` |

When several kinds of change occur together, increase the highest applicable number once. Record the actual behavior and compatibility impact; the first number is based on new functionality and is not reserved only for breaking changes. A documentation-only clarification increases the last number; a revised documented feature or policy increases the second. Never reuse a version for a different completed batch. Use three whole numbers without leading zeros, a prefix, or a suffix in `VERSION` and package metadata.

## Existing versions and independent identifiers

Keep earlier documents, their version numbers, dates, evidence and links unchanged. Start the new numbering sequence at `1.0.0`; do not rename earlier versions to make them fit. Folder names and configuration selectors that identify an existing frontend remain compatible until their own documented migration changes them.

Dependency versions remain the versions published by their maintainers. Database migration names, data-format versions, policy-format versions, API revision counters and signing salts have compatibility or validation meanings of their own. Do not replace them with the project release number. Changing an actual format requires its own compatibility review.

Published content that has a version, including customer policies and accepted purchase terms, follows the three-number rule for newly issued revisions. Keep every earlier published revision and its identifier unchanged, together with the consent records that refer to it. Create a new revision when the content changes; do not rename or overwrite an earlier revision to apply the new numbering. Synchronizing package metadata does not publish a policy or collect customer consent.

## Backend deployments

Both bootstrap and fuzcake run the same versioned backend. The `serviceVersion` GraphQL field returns the packaged version by default. An operator may set `SERVICE_VERSION` to a three-number identifier for a separately versioned deployment; an empty value uses `VERSION`. An invalid nonempty value prevents startup and reports the required format. It must not be used to describe unimplemented features as completed.

The backend image includes `VERSION` in `/app/`. It copies the public version and notice files with read permissions for the application account, including when an extracted archive has restrictive permissions. Source archives must retain the root file. Keep project-owned frontend `package.json` versions and the two root version fields in each `package-lock.json` synchronized with it; dependency entries are independent.

## Distribution and compatibility

Publish a stable release only after verifying the functionality included in its stated scope, upgrade and recovery behavior, deployment prerequisites and known limitations. A successful build, a passing isolated test suite, or the label `1.0.0` alone is insufficient. Read [GUIDE](GUIDE.md) and the affected module contracts before upgrading an installation. Preserve database backups and private configuration; changing the source version does not reset either setup profile or its data.

[Navigation](NAVIGATION.md)
