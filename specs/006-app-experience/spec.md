# Feature Specification: Installable App for Desktop and Phone

**Feature Branch**: `006-app-experience`
**Created**: 2026-12-02
**Status**: Clarified
**Input**: "It has to be an app for PC and phone, on the Play Store, and the current look is ugly."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A redesigned analyst app (Priority: P1)

The analyst desk is rebuilt as an app: a dark operations console for 24/7 fraud teams, with a risk gauge per case, a sidebar on desktop and a bottom tab bar on phones, where a case opens full screen with a back button.

**Independent Test**: On a 375 px phone and a 1366 px desktop, sign in with the demo key, load sample activity, open a case, investigate and decide, without horizontal scrolling and with every control reachable by keyboard on desktop.

### User Story 2 - Install it like an app (Priority: P1)

From the browser (Chrome, Edge, Opera on Windows; Chrome on Android), the user installs Sentinel; it opens in its own window with its icon, and the app shell loads even when the network is down (showing that data needs a connection).

**Independent Test**: The manifest is valid and linked, the service worker registers and caches the shell, icons exist at 192 and 512 px including a maskable one.

### User Story 3 - Play Store package (Priority: P2)

An Android App Bundle (`.aab`) wraps the installed web app as a Trusted Web Activity, signed with an upload key kept on the owner's computer, and the site serves the Digital Asset Links file that proves the app and the site belong together.

**Independent Test**: `.well-known/assetlinks.json` is served with the signing certificate fingerprint; the `.aab` builds; the APK built from it installs on Android.

### Edge Cases

- Offline: the shell opens; API calls fail with a clear message, never stale data from a cache (API responses are never cached, they carry keys).
- A new deploy: the service worker updates its cache version so users never run old JavaScript against a new API.
- Reduced motion: the gauge appears without animation.

## Requirements *(mandatory)*

- **FR-601**: New visual design (dark console, risk gauge, Manrope and Space Grotesk self-hosted), same features and endpoints as 003 and 005.
- **FR-602**: Responsive app layout: sidebar at 1000 px and wider; bottom tab bar below; full-screen case view with back navigation on phones (`#/alert/{id}`).
- **FR-603**: Web app manifest (`standalone`, theme colours, icons 192/512 and maskable 512) and a service worker that caches only the app shell, versioned per release.
- **FR-604**: Content-Security-Policy stays strict: no third-party origins at all (fonts are self-hosted), plus `worker-src 'self'` and `manifest-src 'self'`.
- **FR-605**: `/.well-known/assetlinks.json` served from configuration (package name and one or more comma-separated SHA-256 fingerprints via environment variables, so both the upload key and Google Play's app-signing key can be trusted); 404 when not configured.
- **FR-606**: Android App Bundle built with Bubblewrap; signing key stays on the owner's machine and is never committed.

## Out of scope

- Publishing in the Play Store requires a Google Play developer account owned and verified by the owner (one-time fee and identity check); this feature produces everything up to the upload.
- iOS App Store.

## Clarifications

### Session 2026-12-02

- Q: Language of the interface? → A: English, consistent with the API and the repository aimed at international reviewers.
- Q: Light or dark? → A: Dark by design (night-shift operations console); colours carry risk meaning.
