# Reflection · Android sample

A small test app that tries the Reflection workflow on a phone. It is built with Expo (SDK 58), TypeScript and Expo Router. The **Talk**, **Goals** and **Summary** tabs are a frontend-only sample: replies are pre-written, the goals and contexts are synthetic, and everything resets when the app reloads. The **PC** tab connects to the Reflection desktop app's phone server and works with your real sessions, which stay on the PC. The phone stores nothing.

## Screens

- **Talk**: pick a feeling (Depressed, Tired, Lost, Sad, Ready), write a message and get a canned reply. **Session options** sets the depth (Light, Standard, Deep) and which contexts the session uses. **Help** opens the same help card as the desktop app.
- **Goals**: sample goals with milestones you can tick, and the contexts with their entries.
- **Summary**: **End session** writes a short summary and adds an entry to each selected context. **Undo changes to contexts and goals**, **Continue session** and **New session** work as in the desktop design.
- **PC**: log in to the desktop app (Settings → Phone access → **Start phone server** on the PC, then enter the address it shows, the username and the password). It lists the PC's saved sessions by name. Open one to read and continue it, or choose **New chat**. Replies come from the local model on the PC, and **End session** commits on the PC (summary, context and goal updates). The login and fetched chats live in memory only, and a chat follows the PC with long polling while it is open. See "Phone access" in the main `README.md`.

Messages that match the desktop app's danger or medical checks (ported from `app/safety.py` to `src/utils/safety.ts`) get the same fallback replies, and a danger reply offers **Open Help**.

Colors, labels and feeling icons come from `UI design.md` and `logos/`.

## Run it

From this folder in PowerShell:

```powershell
npm install
npx expo start --lan --go
```

Open **Expo Go** on an Android phone on the same Wi-Fi and scan the QR code, or press `a` to open it on a running Android emulator.

The PC tab uses plain HTTP to the PC. Expo Go allows that. A development or release build blocks cleartext HTTP on Android by default. Before building one, add `expo-build-properties` (`npx expo install expo-build-properties`) with `"android": { "usesCleartextTraffic": true }` in `app.json`.

## Checks

```powershell
npx tsc --noEmit
npx expo lint
npx expo-doctor
```

## Layout

- `src/app/` routes only: `(tabs)/index.tsx` (Talk), `(tabs)/goals.tsx`, `(tabs)/summary.tsx`, `(tabs)/pc.tsx`, `pc/[id].tsx` (a PC chat, `new` for a new one), `help.tsx` (modal)
- `src/pc/` the PC phone-server client (`client.ts`) and the in-memory connection (`pc-store.tsx`)
- `src/screens/` screen bodies
- `src/components/` button, chip, feeling picker, tab bar
- `src/state/reflection-store.tsx` in-memory state (reducer + context)
- `src/data/sample.ts` synthetic goals and contexts
- `src/utils/` mock replies, safety checks, session title and summary text
