# Putting ToDo It on the Mac App Store

The Mac app is built and signed by Codemagic (workflow **Mac · App Store** in `codemagic.yaml`), from the private
GitHub repo `tdargenio/todoit`. These are the one-time steps only you can do (your Apple account, prices, legal).

| Thing | Value |
|---|---|
| Bundle ID | `com.tdargenio.todoit` |
| Subscription group | ToDo It Premium |
| Subscription product ID | `com.tdargenio.todoit.premium.monthly` |
| Price | $4.99 / month, with a **1 week free** introductory offer |
| Team | 2S26N9UF9X (the one your iPhone apps use) |

## 1. Register the app ID (developer.apple.com)
1. **Certificates, Identifiers & Profiles → Identifiers → +**.
2. **App IDs → App**, platform **macOS**, description `ToDo It`, **Explicit** bundle ID `com.tdargenio.todoit`.
3. Leave the capabilities as they are (In-App Purchase is on by default) and **Register**.

## 2. Create the app (appstoreconnect.apple.com)
1. **Apps → + → New App**. Platform **macOS**. Name: `ToDo It: A Smarter To-Do List/Planner`
   (if the name is taken, try `ToDo It – Smarter Planner`). Language English (U.S.), bundle ID
   `com.tdargenio.todoit`, SKU `todoit-mac`, full access.
2. Open **App Information** and copy the **Apple ID** number. Put it in `codemagic.yaml`
   (`APP_STORE_APPLE_ID`), or send it to Claude to do it.
3. Category: **Productivity**. Privacy Policy URL: the same one as the Microsoft Store
   (https://claude.ai/artifact/CyMsusiV5uMuJEngi8Cihf).

## 3. The subscription
1. **Monetization → Subscriptions → Create** a group named `ToDo It Premium`.
2. In it, **Create** a subscription: reference name `ToDo It Premium Monthly`, product ID
   `com.tdargenio.todoit.premium.monthly`.
3. Duration **1 month**, price **$4.99** (USD, other countries follow automatically).
4. Localization (English): display name `ToDo It Premium`, description `Everything in ToDo It, every month`.
5. **Introductory Offers → +**: all countries, type **Free**, duration **1 week**.
6. Review screenshot: a picture of the Membership card in Settings (Claude can make one).
7. In the group's localization, set the display name `ToDo It Premium`.
8. The first time, the subscription is sent for review **together with the app** (step 6).

Also sign the **Paid Apps Agreement** under **Business** if it isn't active yet (you need it for any paid subscription).
The bank and tax forms there are yours to fill in.

## 4. Codemagic: one secret
Codemagic needs a private key to make the Mac signing certificates for you:
1. On any computer with a terminal (PowerShell works):
   `ssh-keygen -t rsa -b 2048 -m PEM -f mac_distribution_private_key -q -N '""'`
2. In Codemagic open the **todoit** app (add the GitHub repo `tdargenio/todoit` first:
   **Add application → GitHub → todoit**, type **Other**, it finds `codemagic.yaml`).
3. **Environment variables**: name `CERTIFICATE_PRIVATE_KEY`, value = the whole content of the file
   `mac_distribution_private_key` (including the BEGIN and END lines), group **`mac_signing`**, **Secret** ticked.
4. Keep that file somewhere safe and private (not in the project folder); delete it from the desktop.

The App Store Connect API key is already connected (the one the iPhone apps use: "M4TH App Store Connect").

## 5. Build and upload
In Codemagic, **Start new build → Mac · App Store**. About 15 minutes. It uploads the signed `.pkg`
to App Store Connect, where it appears under **TestFlight → macOS** after Apple processes it.

To try it on your Mac first: install **TestFlight** from the Mac App Store, add yourself as an internal tester,
and open ToDo It from there. Purchases in TestFlight are free test purchases.

## 6. Send it to App Review
In App Store Connect, open the macOS version:
- Screenshots: at least one at 2880×1800 (or 1440×900). Claude can make these.
- Description, keywords and promotional text: same as `store/LISTING.md`.
- **In-App Purchases and Subscriptions**: add `ToDo It Premium Monthly`.
- App Review notes (paste):
  > ToDo It opens with sample tasks. To try everything, tap "Start free week" in Settings → Membership
  > (Apple's 1-week free introductory offer, then $4.99/month). Microsoft 365 email linking is optional
  > and needs a work or personal Microsoft account; everything else works without signing in.
- Pick the build Codemagic uploaded, then **Add for Review → Submit**.

## Good to know
- Mac data lives in the app's sandbox (`~/Library/Containers/com.tdargenio.todoit`). Windows and Mac don't sync.
- The hidden work access code is **not** in the Mac app: Apple only allows unlocking through its in-app purchase.
- The version number comes from `mac/project.yml` (`MARKETING_VERSION`); the build number goes up by itself.
- Microsoft 365 on the Mac signs in through the web browser and returns to `http://localhost`, so that
  redirect must be on the Entra app registration (Authentication → Mobile and desktop applications).
