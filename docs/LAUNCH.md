# Launch playbook

How to give Zib the best shot at stars. The single biggest lever is a **demo GIF/video** — Zib is funny and visual, and nobody stars from a text description. Everything else supports that.

## Before you post (10-minute checklist)

- [x] **Demo clip.** A looping `docs/demo.gif` (+ `docs/demo.mp4` for X/HN) already ships, choreographed from Zib's real face. **Optional but worth it:** replace it with a 30–60s *live* screen capture — talk to him, insult him (watch him go angry/red), ask "am I safe?", copy text and ask "what's this?", plug in a USB stick for the warning, leave him alone so he wanders. A real recording with his voice will outperform the canned clip. Tools: ShareX, ScreenToGif, or OBS.
- [ ] **Create the GitHub repo** and push:
  ```powershell
  gh repo create zib --public --source . --remote origin --push
  ```
- [ ] **Set the social preview image** → repo **Settings → General → Social preview** → upload `docs/social-preview.png`. (This is the image that shows when the link is shared anywhere.)
- [ ] **Add topics** (Settings or the ⚙ by About): `llm`, `ollama`, `local-llm`, `desktop-pet`, `ai-companion`, `python`, `pyside6`, `voice-assistant`, `privacy`.
- [ ] **Fill the About blurb:** *"A rude little alien that lives on your desktop and runs 100% locally. Hears, sees, remembers, reacts, guards your PC."*
- [ ] **Edit two placeholders:** replace `YOUR_NAME` in the README clone URL, and put your real name/handle in `LICENSE`.
- [ ] Skim the README once on GitHub so the images render.

## Where to post (in order of fit)

1. **r/LocalLLaMA** — the best fit by far (local + Ollama + GPU is exactly their world). Post the GIF.
2. **Show HN** — Hacker News. Good for novel/delightful projects.
3. **r/Python**, **r/artificial**, **r/ollama**.
4. **X/Twitter** — tag the local-AI crowd; the GIF does the work.
5. Optionally **Product Hunt** once the README and demo are polished.

Post the GIF natively on each platform (don't just link the repo) — the clip is what gets upvotes; the repo link goes in a comment or below.

---

## Draft — Show HN

**Title:** `Show HN: Zib – a rude desktop alien that runs 100% locally`

**Body:**
> I wanted the alien from *Her*, but grumpier and fully offline. Zib is a small desktop companion that hears you, sees your screen and webcam, remembers you, sets reminders, pipes up on its own, bonds with you over real days, guards your PC for threats, and reads your clipboard — all on a local Ollama model, with faster-whisper for speech and Kokoro for voice. Nothing leaves the machine; there are no API keys.
>
> He's deliberately foul-mouthed (it's the fun of it), his face actually emotes, and when you ignore him the window wanders around your desktop. It's Windows + Python, ~260 tests, MIT.
>
> Repo: <link> — demo clip in the README. Happy to go into the architecture (it's a PySide6 window + a background "hear → think → speak → remember" loop, with a little bracket protocol the model uses to trigger real actions).

## Draft — r/LocalLLaMA

**Title:** `I built a foul-mouthed desktop alien that runs entirely on local models (Ollama + faster-whisper + Kokoro)`

**Body:**
> [GIF here]
>
> Meet Zib. Everything runs on my own GPU — chat on a local Ollama vision model, speech-to-text with faster-whisper, voice with Kokoro. No cloud, no API keys, webcam/screen/clipboard frames never leave the PC.
>
> What he does: real-time voice chat, sees your screen and webcam on demand, remembers facts/grudges/mood and a dated diary, reminders & timers, unprompted in-character reactions, a bond that deepens over real days, a face that actually emotes, auto-naps to free the GPU when you game, a defensive-only security watch (warns about new ports/USB drives/pending updates, never touches anything), and a clipboard helper. He also wanders your desktop when ignored.
>
> Default brain is a 35B vision MoE, but `ZIB_MODEL` lets you drop to a smaller vision model on lighter hardware. Windows + Python, MIT, ~260 tests. Repo: <link>
>
> Happy to answer anything about the setup — the trickiest part is that the voice/torch stack lives in its own venv so it doesn't tangle with the GUI.

## Draft — X/Twitter

> I built Zib: a rude little alien that lives on my desktop and runs 100% locally. 🛸
>
> He hears me, sees my screen, remembers me, reminds me, guards my PC, reads my clipboard, emotes, and wanders off when I ignore him. No cloud. No API keys.
>
> Open source (MIT): <link>
>
> [GIF]

---

## After posting

- Reply to every comment fast for the first couple of hours — engagement drives ranking on all of these.
- Pin a comment with the repo link and a one-line "how it works."
- If someone hits a setup snag, fix it and say so in-thread — visible responsiveness earns stars.
- Don't ask for stars. Show the thing; the stars follow the GIF.
