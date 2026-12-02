# Android app (Trusted Web Activity)

The Android app wraps the installable web app (`/app/`) with [Bubblewrap](https://github.com/GoogleChromeLabs/bubblewrap): Chrome on the phone opens the site full screen, with the app's icon and no address bar, after verifying `/.well-known/assetlinks.json`.

- Package: `com.diegotddd.sentinel`, version 1.0.0, Android 7.0+ (API 24), target API 36
- Configuration: [`twa-manifest.json`](twa-manifest.json) (no secrets; the signing key lives outside the repository)

## Build

Requires Node, JDK 17 and the Android SDK (build-tools 36.1.0). From a folder that holds `upload-keystore.jks` one level up:

```bash
npx @bubblewrap/cli update --skipVersionUpgrade   # generates the Gradle project from twa-manifest.json
BUBBLEWRAP_KEYSTORE_PASSWORD=... BUBBLEWRAP_KEY_PASSWORD=... npx @bubblewrap/cli build
```

Outputs `app-release-bundle.aab` (Play Store) and `app-release-signed.apk` (direct install).

## Digital Asset Links

The server publishes the fingerprints from the environment:

```
SENTINEL_ANDROID_PACKAGE=com.diegotddd.sentinel
SENTINEL_ANDROID_SHA256=<upload key SHA-256>,<Google Play app-signing key SHA-256>
```

The upload key fingerprint is configured now. After the first upload to Google Play, add the app-signing key fingerprint shown in Play Console (*Setup > App integrity*), otherwise the Play-installed app shows an address bar.
