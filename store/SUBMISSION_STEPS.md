# Publishing v24.1.0.0 to the Microsoft Store

Everything here happens in **Partner Center** (partner.microsoft.com → Apps and games → *To-Do It: A Smarter To-Do List/Planner*). You do the clicking; the files are ready.

> **Before sending 24.1.0 to everyone** (a private package flight is fine now):
> 1. Publish the updated privacy page. It promises an update before phone sync is released.
> 2. Have the phone app available: Settings tells people to get ToDo It on their phone.
> 3. In the listing, change "stored only on your PC" to mention optional phone sync through the person's own OneDrive.
> 4. In the certification notes, change "All data is stored locally" the same way.

Ready files:
- Package: `release\v24.1.0.0\ToDoIt_24.1.0.0_x64.msix`. It's unsigned; the Store signs it.
- Listing text: `store\LISTING.md`
- Screenshots: `store\screenshots\` (10 images, 1920×1080)

---

## Step 1: Create the subscription add-on (do this first)

1. Open the app → **Add-ons** → **Create a new add-on**.
2. Product type: **Subscription**.
3. Product ID: `todoit.premium.monthly`. It can never change, and customers never see it.
4. In the add-on submission:
   - **Properties**
     - Subscription period: **1 month**.
     - Free trial: **No free trial** (recommended; see the note below).
   - **Pricing and availability:** base price **$4.99 USD**. Leave the other markets on their automatic converted prices.
   - **Store listings:**
     - Title: `To-Do It Premium`
     - Description: `Unlimited tasks, tracker items, notes and habits, reminders, Excel export, all themes and on-device learning. Billed monthly. Cancel any time.`
     - Icon: `packaging\Assets\Square300x300Logo.png`
5. **Submit the add-on.** It goes through certification like the app.

**The app finds this add-on by itself.** It looks up the subscription in your Store listing, so no code change is needed once the add-on exists.

**Why "No free trial" on the add-on:** the app already gives every new user 7 days with everything unlocked and no card needed. If you also turn on the Store's 1-week trial, users get 7 more free days (14 in total) and must enter a card to start.

- The 1-week Store trial is a fine choice if you want card-on-file trials that convert automatically.
- Microsoft offers only a 1-week or 1-month trial, and it can't be changed after publishing.

## Step 2: Start the app update submission

1. Go to the app overview → **Start update** (or **Update** on the current submission).
2. **Pricing and availability:** keep the app **Free**.
   - The 7-day trial and the subscription happen inside the app.
   - Making the app itself paid would charge existing users and break the in-app trial.
3. **Properties:**
   - Category stays Productivity.
   - Privacy policy URL: https://claude.ai/artifact/CyMsusiV5uMuJEngi8Cihf. **First make that page public:** open it, click **Share**, and choose the option that lets anyone with the link view it. The page's source is `store\privacy\index.html`.
   - Support contact info: your support email.
4. **Age ratings:** re-answer the questionnaire if it asks; it should be unchanged.
5. **Packages:**
   - Upload `ToDoIt_24.1.0.0_x64.msix`.
   - **Remove the old 23.0.3.0 package from this submission**, so every customer gets v24.
   - Partner Center should accept the package with no identity errors: it has the same name, publisher and app ID as v23.
   - **Device families:** Windows 10/11 Desktop. The minimum version is 10.0.17763 (Windows 10 1809), the same as before.
6. **Store listings → English (United States):**
   - Description, What's new, Product features and Search terms: paste from `store\LISTING.md`.
   - Screenshots: delete the old ones, upload the 10 new ones in the order listed, and add the captions.
7. **Submission options → Notes for certification:** paste this:

   > To-Do It is a full-trust desktop app (PySide6/Qt WebEngine). runFullTrust is required because it is a Win32 desktop application. No account or sign-in is needed: launch the app and it opens on the Today view with a short tour. Monetization: the app gives a 7-day in-app trial, then offers the "To-Do It Premium" subscription add-on through the Windows.Services.Store API (Settings → Membership, or the "Keep everything" button in the sidebar). After the trial, existing data stays viewable and completable; adding new items asks the user to subscribe. All data is stored locally.

8. Click **Submit to the Store**. Certification usually takes a few hours to 3 business days.

## Step 3: After it's live (recommended)

1. **Install v24 from the Store.** On a PC with v23, it should update in place.
2. **Check that first launch starts fresh.** Your old data is cleared once (as you decided). The tour runs.
3. **Check the trial:** the sidebar card says **7 days remaining**.
4. **Test the purchase:** click **Keep everything**. The Store purchase window should open for To-Do It Premium.
   - You can buy and then cancel from account.microsoft.com → Subscriptions, to see the full cycle.
   - **Purchases only work in the Store-installed app.** The `.exe` in `build\dist` will always say "Developer build".

**Want to test before everyone gets it?** Use a **package flight**: under the app → **Package flights**, create a flight group with your own Microsoft account, upload the same `.msix` there, and install it from the Store on your PC. Then submit to everyone once you're happy.

---

## Rebuilding the package later

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_msix.ps1 -Version 24.1.0.0
```

- **The version must go up every time you upload** (24.1.0.0, 24.1.1.0, …).
- **The script runs all the tests first** and stops if any fail.

## Remaking the screenshots

```powershell
python packaging\store_demo_data.py "$env:TEMP\todoit-storedemo"
$env:TODOIT_DEV="1"; $env:TODOIT_DATA_DIR="$env:TEMP\todoit-storedemo"; $env:TODOIT_SNAPSHOT_PLAN="packaging\store_shots.json"; python -m todoit
```

- **Use a new, empty folder.** The demo data never touches your real data.
- **The screenshots land in `store\screenshots\`.**
