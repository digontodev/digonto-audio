# PROJECT NOTES – Digonto Audio

Updated 17 Dec 2026. Context and rules: [CONTEXT.md](CONTEXT.md).

## Status
- Version in `digonto-app.json`: **1.7.5**
- Newest published release: **v1.7.4 (2026-12-11)**
- Builds: Linux amd64 + arm64 (.deb), Windows (.exe), macOS Intel + M chip (.dmg).
- Shipped in DigontoOS through the apt repo (digonto-os-update).

## Last changes
- 5073ac0 Release 1.7.5: glass rim on windows (4 px, 2 px on small ones), menus and dialogs in our glass
- 20a85a2 Release 1.7.4: no black square around the window, scroll bars 22 px clear of the corners
- b635d3b Release 1.7.3: scroll bars clear of the rounded corners
- a2d7f09 Release 1.7.2: resize arrow only on the border, blur off by default
- 2929c8d Release 1.7.1

## Open
- **Release 1.7.5 is not published.** The 11 Dec run failed (the `macos-15` job was cancelled, so the publish step was skipped). Fix: Actions → Release → *Re-run failed jobs*, or Run workflow with publish=true.
- **Speed (DigontoOS felt slower since 11 Dec):** `_GlassPopups` in `digonto_frame.py` is an app-wide Qt event filter that looks at every event. Change it to react only to `QEvent.Polish` and then put a small filter on each menu/dialog. Keep the look.
- **Every button must work** – full check of all buttons, menus and dialogs (this is the next job in the apps chat).
- Store screenshots: 1 in `assets/screenshots/` – add up to 4.
- Real menus in the DigontoOS top bar (global menu) for this app, like macOS.

## Next steps
1. Button/menu check and fixes (apps chat), then release with a higher version.
2. Speed fix of the glass event filter (same change in all 16 apps).
3. Keep `digonto_ui.py` / `digonto_frame.py` in step with the other apps.

## Where work happens
Razaur works in 3 chats of the Claude project "Digonto": **DigontoOS and PC**, **apps** (this repo's changes), and one more.
Project docs: `claude/digonto-apps-handoff.md`, `claude/digonto-next-chat-2026-12-16.md`.
