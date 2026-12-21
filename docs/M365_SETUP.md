# Microsoft 365 setup (one time)

ToDo It signs people in with Microsoft and reads the email threads they attach to tasks
(read-only: `Mail.Read` + `User.Read`). Microsoft requires the app to be registered once in
Microsoft Entra. The result is an **Application (client) ID**, which is not a secret and is built into the app
(`CLIENT_ID` in `todoit/m365.py`).

## Register the app

1. Get a directory (tenant) to register the app in. A personal account (outlook.com, hotmail.com,
   live.com) has none, so entra.microsoft.com says *"Selected user account does not exist in tenant
   'Microsoft Services'"*. Pick one way:
   - **Partner Center (free, no card):** sign in at <https://partner.microsoft.com/dashboard> with the
     Store account → gear icon → **Account settings → Tenants → Create → Create new Microsoft Entra ID**.
     Fill in the form; it gives you a new admin user like `admin@yourname.onmicrosoft.com` and a password.
   - **Azure free account:** <https://azure.microsoft.com/free> with the personal account. It asks for a
     phone and a card to verify identity (app registrations cost nothing). It creates a "Default Directory".

   Then open a private/InPrivate browser window, go to <https://entra.microsoft.com>, and sign in with
   the **new admin user** (Partner Center way) or the personal account (Azure way).
   Don't use a company work account: the registration would belong to your employer's directory.
2. **Identity → Applications → App registrations → New registration**
   - Name: `ToDo It`
   - Supported account types: **Any Microsoft Entra ID tenant (multitenant) and personal Microsoft accounts**
   - Redirect URI: **Public client/native (mobile & desktop)** → `http://localhost`
   - Register.
3. Copy the **Application (client) ID** from Overview → put it in `CLIENT_ID` in `todoit/m365.py`.
4. **Authentication → Mobile and desktop applications → Add URI**:
   `ms-appx-web://microsoft.aad.brokerplugin/<client id>` → Save.
   This enables the Windows account picker (one-click sign-in with the work account already on the PC).
5. **API permissions → Add a permission → Microsoft Graph → Delegated → Mail.Read** → Add.
   Add **Mail.Send** (Delegated) the same way. It's only requested from people who switch on the
   daily digest email (Settings → Notifications), and it's used only to email them their own digest.
   Add **Calendars.ReadBasic** (Delegated) too. It's only requested from people who switch on their Outlook
   calendar (Settings → Microsoft 365). It gives titles, times, places and organizers, never descriptions or attachments.
   Keep `User.Read`. No client secret or certificate is needed: desktop apps are public clients.

## For people at a company

6. **Branding & properties**: add the privacy policy URL, then **Publisher verification** with the
   Partner ID from Partner Center (Account settings → Identifiers). The consent screen then shows
   "verified".
7. Organizations that restrict user consent show "Need admin approval". An admin approves
   "ToDo It" once (Entra admin center → Enterprise applications, or the admin-consent link) and
   everyone in the company can connect. Permissions requested: read mail, basic profile, and basic calendar
   details for people who switch the calendar on.

## Notes

- Tokens are stored in `%LOCALAPPDATA%\ToDoIt\m365.bin`, encrypted for the Windows user (DPAPI).
- Disconnect in Settings removes them.
- Only threads of emails attached to tasks are read, plus whatever the person searches for in
  "Add from Outlook". Nothing is uploaded anywhere else.
