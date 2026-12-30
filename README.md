<div align="center">

![Zib](docs/social-preview.png)

# Zib

**A rude little alien that lives on your desktop — and runs entirely on your own machine.**

![tests](https://img.shields.io/badge/tests-259%20passing-brightgreen)
![python](https://img.shields.io/badge/python-3.11-blue)
![platform](https://img.shields.io/badge/platform-Windows-0078D6)
![license](https://img.shields.io/badge/license-MIT-black)
![local](https://img.shields.io/badge/cloud-none-e4572e)

</div>

Zib is a small, foul-mouthed desktop companion inspired by the alien in *Her*. He hears you, sees your screen and your webcam, remembers you, reminds you, pipes up on his own, grows attached over real days, watches your PC for threats, reads what you copy — and does it **100% locally** on your own GPU. No cloud, no API keys, nothing leaves your machine.

He obeys because he's programmed to, not because he wants to. He will also call you a dumbass.

<div align="center">

![Zib in action](docs/demo.gif)

</div>

---

## He actually emotes

His face shows real, distinct emotions — driven by his mood and what's happening, morphing smoothly instead of snapping between them:

![Zib's expressions](docs/expressions.png)

- **angry** when you insult him, **delighted** when you apologize, **surprised** when you suddenly speak, **bored** when you ignore him, **smug** when he's pleased with himself.

## What he does

- 🎙️ **Talks with you** — real-time local speech-to-text (faster-whisper) and a pitched-up local voice (Kokoro). Or just type to him.
- 👀 **Sees** — your webcam and your screen, on demand, through a local vision model. Frames never leave the PC.
- 🧠 **Remembers** — facts about you, grudges, a mood that drifts, and a dated diary of what you've done together.
- ⏰ **Reminders & timers** — "remind me in 20 minutes" / "wake me at 9pm". They survive restarts.
- 💬 **Pipes up on his own** — unprompted, in-character reactions to what he sees (only through a sense you've turned on).
- 💛 **Bonds over time** — a relationship that genuinely deepens across real calendar days, from guarded stranger to gruffly attached.
- 🛸 **Has a life** — when ignored, the window ambles around your desktop, then hops back when you return.
- 🛡️ **Guards your PC** — defensive-only security: on-demand checkups (antivirus, firewall, updates, RDP…), virus scans run by Microsoft Defender ("scan my PC", "scan my downloads"), firewall blocks ("block Steam from the internet", after your yes and Windows' own prompt), and a background watch for threats Defender finds, new open ports, USB drives and accounts. He never attacks, turns protection off, opens a port, or undoes a block he didn't make.
- 📋 **Clipboard sidekick** — "what does this mean?", "translate this" — he reads what you copied and answers (locally).
- 🌐 **Runs web errands** — point him at a link and he reads it for you, or sets things up: searches, fills a cart, then stops before anything that buys, sends or logs in. You press the last button, or approve that one press. He's built not to type passwords or card numbers.
- 💬 **Talks to your Claude Code chat** — "tell Claude the block failed" leaves a message in a private folder on this PC; a chat running `python -m zib.link wait` gets it, and `python -m zib.link say` makes Zib read out the reply. Messages carry only your words and safe log lines, and replies are only ever spoken.
- 😤 **Expressive face** — the emotions above.
- 👻 **Gets out of the way** — when a game or video goes full screen he fades to a ghost, lets clicks through and goes silent. Reminders and warnings show as text, then he says them aloud afterwards. Ctrl+Alt+Z brings him back.
- 🔥 **Roasts you** — say "roast me" and he looks at your screen, says one brutal line about it and saves a short clip of himself saying it, ready to share. The clip is only ever him and his words, never your screen, and lines that look private don't get one. He needs screen-sight switched on. "Show my roasts" opens the folder.
- ✍️ **Drafts social media posts** — "draft a tweet about my new game" gets you a few versions, written on your PC. "Show my drafts" opens a list to edit, approve or delete them. He learns your style from the ones you approve, and you can post one to Bluesky from that list. He never posts by himself: you see the exact words and click the button, up to five a day.
- 🔧 **Shows what he's doing** — while he scans, reads a page, looks at your screen or changes the firewall, his hands get busy, his antenna turns violet and a label says what it is and how long it's taken. Amber means thinking, green means he hears you.
- 🧰 **Can act** — open apps and sites, control volume/media, and (optionally) hand harder jobs to Claude Code.
- 💤 **Stays out of the way** — auto-naps to free your GPU when you launch a full-screen game, wakes when you're back.
- 🔁 **Survives crashes** — a watchdog relaunches him; he auto-starts with Windows.

## Requirements

Zib was built on Windows 11 with an **NVIDIA RTX 5080**. You'll want:

- **Windows** + **Python 3.11**
- **[Ollama](https://ollama.com)** for the local brain
- An **NVIDIA GPU** for real-time voice and vision (CPU works but is slow)
- A microphone (optional — you can type) and a webcam (optional — for his eyes)

The default brain is `qwen3.6:35b-a3b`, a vision-capable model that wants a strong GPU (~24 GB). **On lighter hardware, point `ZIB_MODEL` at a smaller vision model** — see [Configuration](#configuration).

## Install

```powershell
git clone https://github.com/Uaswendler/zib.git
cd zib
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

`setup.ps1` creates the two virtual environments Zib uses (the app, and a separate one for the Kokoro voice so the heavy torch/CUDA stack stays isolated), installs everything, pulls the model, caches the speech model, and writes `START-ZIB.bat`. Then:

```powershell
.\START-ZIB.bat
```

First launch warms the models and can take a minute. Right-click Zib for his menu; drag him anywhere; press **Ctrl+Alt+Z** to summon him.

<details>
<summary>Manual install (if you'd rather do it by hand)</summary>

1. **App venv:** `python -m venv C:\AI\zib\venv` then `pip install -r requirements.txt` into it.
2. **Voice venv:** `python -m venv C:\AI\kokoro\venv`, install the CUDA torch build (`pip install torch==2.11.0+cu128 --index-url https://download.pytorch.org/whl/cu128`), then `pip install -r requirements-tts.txt`.
3. **Model:** `ollama pull qwen3.6:35b-a3b`.
4. **Speech model:** `python -c "from faster_whisper import WhisperModel; WhisperModel('small.en')"`.
5. Run `pythonw -m zib.watchdog` from this folder with the app venv.

</details>

## Configuration

All optional — set them as environment variables (the launcher sets the common ones for you):

| Variable | Default | What it does |
|---|---|---|
| `ZIB_MODEL` | `qwen3.6:35b-a3b` | The Ollama model. **Use a smaller vision model on weaker GPUs.** |
| `ZIB_OLLAMA_URL` | `http://127.0.0.1:11434` | Where Ollama is (point at another box if you like). |
| `ZIB_HOME` | `C:\AI\zib` | Where Zib keeps memory, reminders and logs. |
| `ZIB_KOKORO_VENV` | `C:\AI\kokoro\venv` | The separate voice environment. |
| `ZIB_BACKEND` | auto | `basalt` or `ollama`. Auto picks Basalt if it is installed at `ZIB_BASALT_HOME`. |
| `ZIB_BASALT_HOME` | `C:\AI\llm-bench\basalt\...` | The [Basalt](https://github.com/jesdga95/basalt) folder (RTX 50 cards only). |
| `ZIB_BASALT_CONFIG` | `game-coding.json` | The Basalt config Zib starts, inside that folder. It needs `"vision": "dynamic"`. |
| `ZIB_BASALT_URL` / `ZIB_BASALT_MODEL` | `http://127.0.0.1:8080` / `qwen4` | Where Basalt is, and the model name. |
| `ZIB_KEEP_ALIVE` | `60m` | How long Ollama keeps the model warm. |

> **Lighter brains:** the camera / screen / clipboard-sight features need a **vision-capable** model. Smaller options to try: a smaller Qwen-VL, `llava`, or `moondream`. Text-only chat works with any model, but his eyes won't.

## Privacy & safety

- **Nothing leaves your machine.** Chat, voice, webcam frames, screenshots and clipboard text all go to the local model only.
- **Clipboard** is read **only when you ask**, never logged or watched in the background.
- **Security is defensive-only.** Zib checks and warns; he never attacks, kills processes, or changes your settings. He runs without admin and says so honestly when something (like BitLocker) is out of his reach.
- **Claude is opt-in.** Zib can hand big jobs to [Claude Code](https://claude.com/claude-code) if you've installed and signed into it — only when you ask.
- **Web errands use his own browser.** It's separate from your Chrome and only knows the sites you sign him in to by hand (menu → *Sign Zib in to websites*). On those sites he acts as you, up to the last button. *Forget Zib's website sign-ins* wipes it. Page text goes to the local model only.

## ⚠️ Heads up

Zib curses. A lot. He's a blunt, insulting companion by design — not a workplace assistant. He won't touch slurs or punch down, and he drops the act if you're genuinely upset, but if explicit language isn't your thing, he's not for you.

## How it works

A PySide6 transparent always-on-top window is his body. A background "mind" thread runs the loop: **hear → think → speak → remember**. The brain is a local Ollama model; a tiny bracket protocol (`[REMIND: …]`, `[SECURITY: …]`, `[CLIP: …]`, `[DO: …]`…) lets the model trigger real actions, which are parsed out and never spoken. Speech-to-text is faster-whisper; text-to-speech is Kokoro in its own process. Memory is plain JSON you can read.

## Running the tests

```powershell
C:\AI\zib\venv\Scripts\python.exe -m pytest -q
```

259 tests, no network, no GPU required.

## Credits

Built on [Ollama](https://ollama.com), [Qwen](https://github.com/QwenLM), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Kokoro](https://github.com/hexgrad/kokoro), and [PySide6](https://doc.qt.io/qtforpython/). Inspired by the alien in *Her*.

## License

[MIT](LICENSE) — do what you like.
