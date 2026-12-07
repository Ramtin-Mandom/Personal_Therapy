# Reflection · Android sample

A small, frontend-only test app that tries the Reflection workflow on a phone. It is built with Expo (SDK 58), TypeScript and Expo Router. It has no model, API, network calls or storage: replies are pre-written, the goals and contexts are synthetic sample data, and everything resets when the app reloads.

## Screens

- **Talk**: pick a feeling (Depressed, Tired, Lost, Sad, Ready), write a message and get a canned reply. **Session options** sets the depth (Light, Standard, Deep) and which contexts the session uses. **Help** opens the same help card as the desktop app.
- **Goals**: sample goals with milestones you can tick, and the contexts with their entries.
- **Summary**: **End session** writes a short summary and adds an entry to each selected context. **Undo changes to contexts and goals**, **Continue session** and **New session** work as in the desktop design.

Messages that match the desktop app's danger or medical checks (ported from `app/safety.py` to `src/utils/safety.ts`) get the same fallback replies, and a danger reply offers **Open Help**.

Colors, labels and feeling icons come from `UI design.md` and `logos/`.

## Run it

From this folder in PowerShell:

```powershell
npm install
npx expo start --lan --go
```

Open **Expo Go** on an Android phone on the same Wi-Fi and scan the QR code, or press `a` to open it on a running Android emulator.

## Checks

```powershell
npx tsc --noEmit
npx expo lint
npx expo-doctor
```

## Layout

- `src/app/` routes only: `(tabs)/index.tsx` (Talk), `(tabs)/goals.tsx`, `(tabs)/summary.tsx`, `help.tsx` (modal)
- `src/screens/` screen bodies
- `src/components/` button, chip, feeling picker, tab bar
- `src/state/reflection-store.tsx` in-memory state (reducer + context)
- `src/data/sample.ts` synthetic goals and contexts
- `src/utils/` mock replies, safety checks, session title and summary text
