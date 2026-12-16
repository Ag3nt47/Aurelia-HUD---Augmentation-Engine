# Tool Center release contract v1

This contract stages independent applications for Aurelia without turning them into bundled
components. Each application keeps its own version, installer, release notes, standalone launcher,
permissions, update policy and rollback path.

Tool Center v1 is an evidence catalog. It does not download, install, launch, stop or update an
application by itself. A human approval starts the platform installer or the application's existing
updater, and that application remains authoritative for privileged actions.

## Records

- `release-candidate.schema.json` records one exact source revision and the evidence still required
  before that revision can be called Tool Center-ready.
- `compatibility-matrix.schema.json` records which exact released application versions have passed
  the current Aurelia Wire Bus and lifecycle checks.
- `fixtures/palamedes-candidate.json` is the current Palamedes provider candidate. It is deliberately
  blocked: provider CI passing is not signed-installer or rollback evidence.
- `fixtures/compatibility-matrix.json` is the first staged matrix. A blocked row is discovery
  evidence, not permission to install or connect the application.

## Ready gate

A release candidate may be marked `ready` only when all of these are true:

1. `release_version` is a published strict SemVer version built from `source_revision`.
2. Every supported platform has an immutable artifact name and SHA-256 digest.
3. Windows installers pass Authenticode verification, macOS installers pass Developer ID and
   notarization verification, and Linux artifacts pass the publisher's declared package or detached
   signature verification.
4. Installed launch, provider handshake, standalone launch and clean shutdown pass on that platform.
5. Updating from the previous supported version and restoring that version after an injected failure
   both pass. The prior installer and user data remain recoverable.
6. The provider supports a Wire Bus version accepted by Aurelia, exposes only declared capabilities,
   and retains standalone behavior when Aurelia or Consilium is unavailable.
7. No blocker remains.

A compatibility row may be marked `compatible` only when its referenced release candidate is
`ready`, its released version and source revision match, and the matrix Wire Bus version appears in
the provider's declared versions.

## Trust boundaries

- Consilium's signed `.consilium-module.json` packages prove the identity and integrity of prompt
  modules. They do not sign or approve an independent application's installer.
- A provider manifest describes capabilities; it is not an executable allowlist and carries no
  credential, shell command, update URL or approval token.
- Release URLs and hashes are display and verification inputs. Tool Center must not follow a URL or
  execute an artifact before the ordinary human approval and platform checks.
- Provider output and application metadata remain untrusted data. They cannot create a grant or
  approve an operating-system action.
- Failed verification leaves the existing application untouched. Failed updates restore the prior
  version or retain both copies for manual recovery; they never delete the only known-good copy.

## Current staging result

Palamedes PR #12 supplies a least-privilege read-only provider candidate at source revision
`bf4b58981376e0728813b23c65bc1869c73c39c1`. Its local 92-test suite, production build and refreshed
hosted checks pass, and it is merged into Palamedes `main` at `368ac21016db6db5ce54f1f8653872d1912d42ed`.
A signed release and installed rollback acceptance remain gates, so the matrix keeps it blocked.

Consilium 0.3.79 is listed only to make the pending integration explicit. The released build does not
contain #880, so it is not Wire Bus-compatible in this matrix.

Run both Wire Bus and Tool Center checks with:

```sh
npm ci --ignore-scripts
npm test
```
