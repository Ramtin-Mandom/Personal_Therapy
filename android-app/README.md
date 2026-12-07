# Reflection · Android app

Reflection on a phone, built with Expo (SDK 58), TypeScript and Expo Router. It is a client of the Reflection desktop app: it logs in to the PC's phone server (Settings → Phone access → **Start phone server** on the PC) and works on the sessions, contexts and goals stored there. Replies come from the local model on the PC. The phone stores nothing: the login and everything it fetched are kept in memory and forgotten when the app closes.

## Screens

- **Login**: the PC address the desktop app shows (for example `192.168.1.20:8765`), the username and the password.
- **Talk**: the session in progress. Pick a feeling (Depressed, Tired, Lost, Sad, Ready) and write; the PC answers. **Session options** sets the depth (Light, Standard, Deep) and the session's contexts. **Stop** stops a reply, **End session** commits it on the PC, and **Help** opens the help card. The transcript follows the PC with long polling, so a reply or a change made on the PC shows up by itself.
- **Sessions**: the PC's saved sessions by name. Tap one to continue it on Talk, or choose **New session**. **Log out** is here.
- **Goals**: active goals with their milestones (tap to mark met or not met), latest note and contexts, and each context's text.
- **Summary**: End session for the session on Talk, then the summary the PC wrote and what changed, with **Undo changes to contexts and goals**, **Continue session** and **New session**.

A message with a danger cue (the same check as `app/safety.py`, in `src/utils/safety.ts`) gets **Open Help** under its reply. See "Phone access" in the main `README.md` for setup and security notes.

Colors, labels and feeling icons come from `UI design.md` and `logos/`.

## Run it

From this folder in PowerShell:

```powershell
npm install
npx expo start --lan --go
```

Open **Expo Go** on an Android phone on the same Wi-Fi and scan the QR code, or press `a` to open it on a running Android emulator.

The app talks plain HTTP to the PC on your Wi-Fi or Tailscale. Android blocks that by default in installed builds, so `app.json` turns on `usesCleartextTraffic` through `expo-build-properties`.

## Checks

```powershell
npx tsc --noEmit
npx expo lint
npx expo-doctor
```

## Layout

- `src/app/` routes only: `login.tsx`, `(tabs)/index.tsx` (Talk), `(tabs)/sessions.tsx`, `(tabs)/goals.tsx`, `(tabs)/summary.tsx`, `help.tsx` (modal). The tabs redirect to the login screen when logged out.
- `src/pc/client.ts` requests to the PC's phone server
- `src/state/reflection-store.tsx` the login, the session on Talk (followed by long polling) and the fetched goals, in memory
- `src/screens/` screen bodies
- `src/components/` button, chip, feeling picker, tab bar
- `src/data/settings.ts` feelings and depths
- `src/utils/safety.ts` the danger check and help text
