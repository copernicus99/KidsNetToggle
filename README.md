# KidsNetToggle

A local Flask web app for a Windows laptop connected to **JIMSNET_DAD_ONLY**.
Two buttons control **JIMSNET_GUEST** on the Zyxel APs and the **Garage AP's
LAN1 output**, which feeds only the kids' gaming-PC switch.

The app never changes Dad Only, AP radio settings, or the AP uplink. It uses
Nebula browser automation, so no Pro Pack API subscription, MAC/IP device lists,
VLAN changes, or managed-switch configuration are required.

## Run on Windows

1. Install Python 3.11+ from https://www.python.org/downloads/windows/.
2. Clone this repository, or download/extract its ZIP. Double-click **Install.cmd**.
3. Stay connected to **JIMSNET_DAD_ONLY**, then double-click **Start.cmd**.
4. On first start, choose a local app password of at least 12 characters. It is
   separate from Nebula, ASUS, and Wi-Fi passwords.
5. Open **http://localhost:5057** and sign in.
6. Expand **Setup & Nebula sign-in**. Use **Open Nebula login** to sign in on
   the laptop's automation browser, then **Start guided setup**.
7. Follow the progress messages. Continue is clicked in the web app; blue-banner
   control selections are clicked in the automation browser.
8. Use **Check status**, then test **Kids OFF** and **Kids ON** from an actual
   kids Wi-Fi device and Ethernet PC. Check that Dad Only remains online.

Port 5057 avoids Flask's usual port 5000. Use `Start.cmd --port 5060` if needed.
Keep the server console and laptop running while you want web controls available.
After a completed change, its settings remain in effect even if the app stops.

### PyCharm

Open the cloned folder. Select `.venv\Scripts\python.exe` as its interpreter,
and run `run.py`. The same entry point is available as `python -m kidsnet`.
Do not enable Flask debug/reload: the automation worker must run only once.
Waitress serves Flask with a dedicated, separate Playwright worker thread.

For a safe UI preview, use **Demo.cmd** or `python run.py --demo`. Demo mode
stores its separate password/configuration under a `demo` directory, uses
in-memory connection states, and never opens Nebula or touches network hardware.

## Current status and button behavior

- The dashboard reads both saved controls when opened after setup.
- Wi-Fi and LAN1 show separate ON/OFF, checking, applying, and unverified states.
- If both are ON, ON is selected and disabled; if both are OFF, OFF is selected
  and disabled. Mixed or unknown values are shown explicitly.
- While an action is running, overlapping network actions are disabled in the
  UI and rejected on the server. Status polling continues while the job runs.
- An ON/OFF action waits two minutes after submission, reloads each Nebula page,
  and checks the persisted switch value before marking it verified.
- **Refresh every minute** is on by default and can be turned off. It pauses while the browser is being used
  for manual sign-in/setup; a successful Check status resumes it.
- Timestamps show when each status was last read. Lost app connectivity marks
  displayed values stale and disables network buttons until polling recovers.

**These are saved cloud settings, not packet-level internet tests.** Offline APs,
pending firmware updates, or configuration synchronization failures can prevent
enforcement. Confirm Nebula shows the AP online and up to date. An earlier Garage
status screenshot showed LAN1 Down: confirm the gaming switch is actually
connected there before relying on this app.

## Physical topology and coverage

| Control | What it changes | What stays available |
| --- | --- | --- |
| Guest Wi-Fi | JIMSNET_GUEST enabled flag in the selected Nebula site | JIMSNET_DAD_ONLY on that same AP |
| Gaming Ethernet | Per-device Garage LAN1 enabled flag | AP uplink, both AP radios, Dad Only |

The gaming switch must have **no other uplink**. Any device downstream of LAN1
loses its router/internet path when disabled; local switch-to-switch traffic can
continue. No Ethernet devices outside that path are controlled.

**Leave ASUS guest broadcasts disabled on every band.** This app controls Zyxel
only. An ASUS guest SSID that remains enabled is another route to internet access.
The ASUS can continue broadcasting Dad Only. Cellular service or another usable
Wi-Fi/Ethernet path is outside these controls.

## Guided setup details

The organization, site, and AP names must match Nebula exactly. The default AP
label is `Garage`; change it if Nebula displays a different name/case.

Organization/site checks accept visible dropdown input values, selected option
labels, and text. Hidden menu options do not satisfy the check. After the first
control is taught, the organization/site IDs in its URL must match subsequent
pages, even when two organizations or sites share the same display name.

For the guest control, open **Configure → Access points → SSID settings**, simple
mode, with JIMSNET_GUEST visible. Teach its name field, Enabled switch, and Save
button. The name guard prevents applying the guest action to Dad Only.

For Ethernet, open **Configure → Access points → AP & port settings**, scroll
to the AP table and leave the dialog closed. The app opens the exact AP row.
Teach LAN1's Enabled switch inside that dialog, then OK and the main Save button.
Do not teach the site-wide defaults or the small override/lock switch. If the
field is inherited/locked, cancel setup, enable its per-AP override manually,
save the intended current state, then restart setup.

Selection clicks are intercepted; setup does not toggle the network. It opens
and closes the AP dialog with OK without changing fields. Leave no unrelated
unsaved edits in that browser. Both target pages are reloaded to validate the
selected controls before configuration is saved. A cancelled setup retains
the previous configuration. Selector teaching can need adjustment after a
Nebula UI change: rerun setup instead of guessing at controls.

Sign-in sessions are reused in a dedicated browser profile. If expired, use
**Open Nebula login** and sign in interactively again. MFA is completed manually.
If Google refuses sign-in from the automation browser, use a Zyxel-specific
password on your existing account, or set `KIDSNET_BROWSER_CHANNEL=chrome` or
`msedge` before starting to use that installed browser. Changing browser
channels may require signing in again. Do not share the browser profile.

## Partial failures and stopping

The two changes are not atomic. Both are attempted even if one fails; the app
reports each separately and never claims everything is off after partial failure.
It does not roll back a successful OFF if the other control fails. Stop requests
are checked between browser operations; an in-flight browser call may take up
to its timeout to finish. Previously submitted settings remain in effect.
Use Nebula manually to recover if necessary. **Kids ON enables both**, rather
than restoring arbitrary previous mixed settings.

## Storage and local access

Runtime files are stored outside the repository under
`%LOCALAPPDATA%\KidsNetToggle`: a password hash/session secret in `auth.json`,
taught page/control locations in `topology.json`, and signed-in browser data
in `browser-profile`. No Wi-Fi or Nebula passwords are put into source or JSON.
Treat the whole runtime directory as private. Do not upload it to GitHub.

The default server binds only to localhost and requires authentication. Actions
use POST, CSRF tokens, same-origin checks, and strict session cookies. No CORS,
remote command execution endpoint, debug console, or unprotected control URLs
are provided. Only one app process should run against this data directory.

To reset the local app password, stop the app, run
`python -m kidsnet --set-password`, then restart it.

For optional phone access on your private LAN:

```powershell
python run.py --host 0.0.0.0 --allowed-host YOUR_LAPTOP_LAN_IP
```

Open `http://YOUR_LAPTOP_LAN_IP:5057` and allow only the needed Windows Firewall
Private-network access. LAN HTTP is not encrypted; do not port-forward this app
or publish it to the internet. The default localhost mode needs no inbound
firewall exception. SSID names alone are not network isolation: clients on an
unisolated guest network might reach the laptop, so retain the app password.

## Tests

```powershell
.venv\Scripts\python.exe -m pytest -v
```

The suite covers Flask authentication/CSRF, invalid setup, serialized background
work, mixed/partial failures, explicit ON/OFF behavior, persisted-state checks,
control teaching on synthetic Nebula pages, and a real-browser dashboard flow
in demo mode. GitHub Actions runs it on Windows and Linux. Tests never sign in
to the real Nebula site or change the home network.

Live Nebula compatibility still needs the guided setup and end-to-end test on
the Windows laptop; a successful fixture test cannot establish real AP behavior.

References: [Flask + Waitress](https://flask.palletsprojects.com/en/stable/deploying/waitress/),
[Playwright Python](https://playwright.dev/python/docs/library),
[Zyxel per-AP LAN port control](https://community.zyxel.com/en/discussion/22837/how-to-disable-certain-aps-lan-port-access).
