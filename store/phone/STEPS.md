# Getting the phone app into the App Store and Google Play

Expo account: `tdargenio` (already signed in on this PC). Project: https://expo.dev/accounts/tdargenio/projects/todoit
Only `mobile/` is uploaded to build (see `.easignore`). Text and pictures: `store/phone/LISTING.md`.

Run commands from the `mobile` folder.

## 1. Let the phone sign in (once)
entra.microsoft.com → App registrations → ToDo It → Authentication → Add a platform → **Mobile and desktop applications** → custom redirect URI:

    com.tdargenio.todoit://auth

## 2. iPhone
1. App Store Connect → ToDo It: Smarter Planner → **Add Platform** → iOS.
2. Build: `npx eas-cli@latest build -p ios --profile production`
   - Sign in with your Apple ID when asked. Say yes to creating certificates and profiles.
   - Expo registers the widget and its shared folder (App Group) for you. That's why it needs the Apple sign-in.
3. Send it: `npx eas-cli@latest submit -p ios --latest`
4. TestFlight: install it, sign in with Microsoft, add the widget, try a reminder.
5. Fill in the iOS page from `LISTING.md`, choose the build, press Submit yourself.

## 3. Google Play
1. play.google.com/console → create your developer account.
2. Create app: "ToDo It: Smarter Planner", App, Free.
3. Build: `npx eas-cli@latest build -p android --profile production`
   - Say yes to a new Android Keystore. Expo keeps it; every later update needs the same one.
4. Download the `.aab` from the Expo project page. Upload it under Testing → Internal testing first.
5. Fill in the store listing and App content from `LISTING.md`.
6. New personal account: run a Closed test with at least 12 people opted in for 14 days in a row, then Apply for production.

## 4. Before the public release
- Put the updated privacy page live.
- Release Windows and Mac 24.1.0 (phone sync) first or on the same day.

Build numbers go up by themselves. The version people see is `version` in `mobile/app.json`.
