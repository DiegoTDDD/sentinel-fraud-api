# Tasks: Installable App for Desktop and Phone

- [x] T601 Tests: manifest, service worker, icons, CSP without third-party origins, assetlinks configured and not configured
- [x] T602 Self-hosted fonts, logo and icons (192, 512, maskable)
- [x] T603 Redesign: app shell (sidebar, bottom tabs), queue, case with risk gauge, overview, activity, sign-in
- [x] T604 Manifest, service worker (shell cache, versioned), install button
- [x] T605 `/.well-known/assetlinks.json` from environment
- [x] T606 Browser check at 375 px and 1366 px (local Docker): sign-in, demo, queue, case with gauge, investigate, decide on phone, account sheet, overview, no horizontal scroll. Found and fixed: page-level scrolling on desktop (panes now scroll independently), woff2 served as octet-stream, histogram labels too small on phones, gauge sweep driven by requestAnimationFrame stalled in background windows (now a timer, always ends at the score). Installability is checked on the public HTTPS demo.
- [x] T607 Android App Bundle (Bubblewrap 1.28, JDK 17, build-tools 36.1.0; JDK and command-line tools checksums verified against Microsoft's and Google's published values). Package com.diegotddd.sentinel 1.0.0, min API 24, target 36. APK signature verified (SHA-256 7C:BE:6A:16...). A first build failure printed the keystore password in the tool output; that key was discarded and a new one generated before anything used it, and build output is now filtered.
- [ ] T608 README, deploy, verify on the public demo
