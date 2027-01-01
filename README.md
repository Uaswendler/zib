<div align="center">

![Zib](docs/social-preview.png)

# Zib

**A rude little alien that lives on your desktop — and runs entirely on your own machine.**

![tests](https://img.shields.io/badge/tests-1171%20passing-brightgreen)
![python](https://img.shields.io/badge/python-3.11-blue)
![platform](https://img.shields.io/badge/platform-Windows-0078D6)
![license](https://img.shields.io/badge/license-MIT-black)
![local](https://img.shields.io/badge/cloud-none-e4572e)

</div>

Zib is a small, foul-mouthed desktop companion inspired by the alien in *Her*. He hears you, sees your screen and your webcam, remembers you, reminds you, pipes up on his own, grows attached over real days, watches your PC for threats, reads what you copy — and does it **on your own PC**. No subscription, no API keys, and his brain, ears and voice all run locally.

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
- 🔁 **Survives crashes** — a watchdog relaunches him. To start him with Windows, copy his shortcut into the folder that `shell:startup` opens.

## Install

Open **PowerShell** (press Start, type `powershell`, press Enter) and paste this:

```powershell
irm https://raw.githubusercontent.com/Uaswendler/zib/main/install.ps1 | iex
```

It looks at your graphics card, picks a brain that fits, shows you the plan and asks before it installs anything. You don't need Python, Git or admin rights. When it's done, double-click **Zib** on your desktop. The first start can take a minute.

| Graphics card memory | Brain | Total download |
|---|---|---|
| 24 GB | `qwen3.6:35b-a3b` | about 29 GB |
| 8 to 20 GB | `qwen3.5:9b` | about 12 GB |
| 4 to 6 GB | `qwen3.5:4b` (funny less often) | about 9 GB |
| Less, or none | `qwen3.5:4b` (takes about 10 seconds to answer) | about 9 GB |

Smaller brains get extra checks: he only opens, closes or types something if your words asked for it.

You need 64-bit **Windows 10 or 11** and, ideally, an NVIDIA or AMD card. Hearing and speech run on the processor, so the whole card is left for his brain. A microphone and webcam are optional; you can type to him.

Right-click Zib for his menu, drag him anywhere, and press **Ctrl+Alt+Z** to summon him.

- **Update:** quit Zib and paste the same line again. He keeps his memory and the options you chose.
- **Remove:** quit him, then delete `%LOCALAPPDATA%\Zib` and the two Zib shortcuts. That deletes his memory too. Ollama is a separate program; uninstall it from Windows Settings.

<details>
<summary>Prefer to read it first, or change something?</summary>

```powershell
git clone https://github.com/Uaswendler/zib.git
cd zib
powershell -ExecutionPolicy Bypass -File .\setup.ps1 -DryRun
```

`-DryRun` prints every step without doing any of them; leave it off to install. Other options: `-Model gemma4:12b` (any Ollama model that can read pictures), `-ZibHome D:\Zib`, and `-Speech gpu` (NVIDIA only: a bigger download, but better hearing).

</details>

## Configuration

All optional — set them as environment variables (the launcher sets the common ones for you):

| Variable | Default | What it does |
|---|---|---|
| `ZIB_MODEL` | `qwen3.6:35b-a3b` | The Ollama model. **Use a smaller vision model on weaker GPUs.** |
| `ZIB_OLLAMA_URL` | `http://127.0.0.1:11434` | Where Ollama is (point at another box if you like). |
| `ZIB_SPEECH` | auto | `cpu` keeps hearing and speech off the graphics card. The installer sets this. |
| `ZIB_HOME` | `C:\AI\zib` | Where Zib keeps memory, reminders and logs. |
| `ZIB_KOKORO_VENV` | `C:\AI\kokoro\venv` | The separate voice environment. |
| `ZIB_BACKEND` | auto | `basalt` or `ollama`. Auto picks Basalt if it is installed at `ZIB_BASALT_HOME`. |
| `ZIB_BASALT_HOME` | `C:\AI\llm-bench\basalt\...` | The [Basalt](https://github.com/jesdga95/basalt) folder (RTX 50 cards only). |
| `ZIB_BASALT_CONFIG` | `game-coding.json` | The Basalt config Zib starts, inside that folder. It needs `"vision": "dynamic"`. |
| `ZIB_BASALT_URL` / `ZIB_BASALT_MODEL` | `http://127.0.0.1:8080` / `qwen4` | Where Basalt is, and the model name. |
| `ZIB_KEEP_ALIVE` | `60m` | How long Ollama keeps the model warm. |

> **Changing his brain:** run `setup.ps1 -Model <name>`. Pick one that can read pictures, or he can't see your screen or webcam.

## Privacy & safety

- **His brain is local.** Chat, voice, webcam frames, screenshots and clipboard text all go to the model on your PC only. He goes online only for things you ask for: reading a web page, handing a job to Claude, or posting a draft you approved.
- **Clipboard** is read **only when you ask**, never logged or watched in the background.
- **Security is defensive-only.** Zib checks and warns; he never attacks, kills processes, or changes your settings. He runs without admin and says so honestly when something (like BitLocker) is out of his reach.
- **Claude is opt-in.** Zib can hand big jobs to [Claude Code](https://claude.com/claude-code) if you've installed and signed into it — only when you ask.
- **Web errands use his own browser.** It's separate from your Chrome and only knows the sites you sign him in to by hand (menu → *Sign Zib in to websites*). On those sites he acts as you, up to the last button. *Forget Zib's website sign-ins* wipes it. Page text goes to the local model only.

## ⚠️ Heads up

Zib curses. A lot. He's a blunt, insulting companion by design — not a workplace assistant. He won't touch slurs or punch down, and he drops the act if you're genuinely upset, but if explicit language isn't your thing, right-click him and switch on **Clean speech**. He stays just as grumpy, minus the swearing, and he remembers the choice.

## How it works

A PySide6 transparent always-on-top window is his body. A background "mind" thread runs the loop: **hear → think → speak → remember**. The brain is a local Ollama model; a tiny bracket protocol (`[REMIND: …]`, `[SECURITY: …]`, `[CLIP: …]`, `[DO: …]`…) lets the model trigger real actions, which are parsed out and never spoken. Speech-to-text is faster-whisper; text-to-speech is Kokoro in its own process. Memory is plain JSON you can read.

## Running the tests

```powershell
C:\AI\zib\venv\Scripts\python.exe -m pytest -q
```

1171 tests, no network, no GPU required.

## Credits

Built on [Ollama](https://ollama.com), [Qwen](https://github.com/QwenLM), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Kokoro](https://github.com/hexgrad/kokoro), and [PySide6](https://doc.qt.io/qtforpython/). Inspired by the alien in *Her*.

## License

[MIT](LICENSE) — do what you like.
