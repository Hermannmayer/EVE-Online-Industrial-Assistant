# Code Signing Policy

## Purpose

This policy describes how release artifacts for **EVE Online Industrial Assistant** are built, signed, distributed and rotated. Its goal is to let contributors and users verify that a Windows installer or application package was produced from this public repository by the project's GitHub Actions workflow, not from an untrusted local build. Signing does not imply that CCP Games or any third party endorses the project.

## Scope

Signing may cover only build outputs derived from a tagged commit of `Hermannmayer/EVE-Online-Industrial-Assistant`:

- Windows Inno Setup installer (`EVE-Industrial-Assistant-*-x64.exe`)
- Portable archive (`EVE-Industrial-Assistant-*-x64-portable.zip`) and update metadata (`SHA256SUMS.txt`, `update.json`)
- Optional future binaries for this project only

Scripts, test fixtures, documentation, third-party Electron/Node/Python binaries and developer machines are outside the project's signing scope. Third-party components remain subject to their own licenses and signatures.

## Build provenance

1. Release artifacts MUST be built from a clean checkout by the workflow defined in `.github/workflows/release.yml` on GitHub-hosted runners.
2. The workflow builds the React frontend, compiles the Electron TypeScript shell, bundles the pinned Python Sidecar, runs `electron-builder`, and uploads the resulting artifacts to the GitHub Release.
3. Release artifacts MUST NOT be built from uncommitted changes or uploaded manually from a maintainer workstation.
4. The project uses `--publish never` in CI and uploads artifacts explicitly so build and publication steps remain auditable.
5. Build logs and GitHub artifact attestations, when available, should be retained for audit. Signing is performed only after the provenance check succeeds.

## Signing and key custody

- Signing credentials, OAuth tokens and certificate material are stored only in GitHub Actions encrypted secrets or a trusted signing service; they are never committed, attached to issues, or placed in build artifacts.
- Access is limited to project maintainers responsible for releases. Whenever possible, signing uses a hosted service such as SignPath Foundation with short-lived access and policy approval instead of exporting a long-lived private key.
- Contributors do not receive signing credentials. Contributors should sign their own commits when possible, but commit signatures are separate from Windows Authenticode signatures.
- No self-signed certificate or ad-hoc executable renaming may be presented as an official project signature.

## Release verification

Users may verify a downloaded file's Authenticode signature with PowerShell:

```powershell
Get-AuthenticodeSignature .\EVE-Industrial-Assistant-*-x64.exe | Format-List Status,SignerCertificate,TimeStamperCertificate
```

Expected status for an officially signed release is `Valid`; unsigned or invalid releases must not be advertised as signed. Verify the download comes from this repository's GitHub Releases and compare checksums (`SHA256SUMS.txt` / `update.json`) with the release tag. Code signing reduces tampering risk but does not replace malware scanning or checksum review.

## Revocation and incident response

- If a credential, token, build runner or signing certificate is suspected compromised, maintainers must stop publishing signed releases, revoke the credential or request revocation from the signing service, and preserve relevant logs.
- Compromised releases are removed or marked withdrawn in GitHub Releases; a security advisory and replacement version should be published with a clear explanation.
- Certificate renewal/rotation should happen before expiry and be recorded in the release notes. Any change of publisher identity or signing provider must be announced in advance.
- Users should verify signatures and prefer releases published after the incident resolution.

## Current status

The project is preparing a SignPath Foundation application for free open-source code signing. Until an official certificate is issued and enabled in the release workflow, release artifacts should be treated as unsigned community builds. This document is a policy statement, not a claim that signing is already active.
