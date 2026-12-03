# J.A.R.V.I.S 2.0 — Neural Interface & Hybrid Local-First PC Assistant

Jarvis 2.0 is a low-latency, voice-controlled Windows AI assistant featuring an offline persistent wake-word & SAPI speech pipeline, concurrent cloud STT winner selection (Sarvam `saaras:v4` + Google `en-IN`/`en-US`), unified interruptible TTS playback, live background activity & performance telemetry HUD, Windows desktop/WhatsApp automation, CV study focus detection, and local multi-disk RAG knowledge retrieval.

---

## ✨ Features

- **Jarvis 2.0 Hybrid Voice Engine (`jarvis-2.0-performance`)**:
  - **Offline Wake-Word Detection**: Lightweight persistent `sounddevice` 16 kHz ring-buffer acoustic VAD + reusable Windows SAPI wake grammar (zero cloud API calls during standby, cooldown & false-trigger filtering, conflict-free pause/resume handoff).
  - **Reusable Local SAPI STA Recognizer**: Cached `SpInProcRecognizer` context and pre-compiled wake/command grammars (`engine/local_stt.py`).
  - **Concurrent Cloud STT Race**: Races Sarvam `saaras:v4`, Google `en-IN`, and Google `en-US` concurrently with per-provider timeouts and returns the first valid result (`engine/speech.py`).
  - **Unified Interruptible TTS Queue**: Single FIFO playback worker supporting immediate offline SAPI5 acknowledgements, cached Edge-TTS neural voices, Sarvam `bulbul:v3` voice profile, `<20 ms` speech interruption (`interrupt()`), and wake-word echo suppression (`engine/neural_tts.py`).
- **Live Performance & Activity Telemetry**: `PerformanceMonitor` (`engine/perf.py`) tracks real P50/P95/avg latency, CPU%, and RAM MB via `time.perf_counter()` + `psutil`, surfaced in the GUI footer and `"performance report"` voice command, alongside the Antigravity/ChatGPT-style **Background Thinking & Tool Activity** panel (`engine/activity.py`).
- **Local-First Priority Command Router & Contextual Memory**: Instant deterministic execution (`engine/local_router.py`), multi-turn browser search/result opening (*"open Chrome"* → *"search for machine learning courses"* → *"open the second result"*), WhatsApp Desktop automation (`engine/platforms/whatsapp/`), and full C:/D:/E: RAG search (`data/jarvis_rag.db`).
- **Persistent Conversation Memory & Self-Healing**: Multi-session memory (`data/memory.json`), CV focus session (`vision/`, camera off by default until commanded), and AI Brain tool calling across Gemini, Sarvam (`sarvam-105b-conversations`), ChatGPT, and Claude.

---

## 🛠️ Setup & Installation

### 1. Prerequisites
- Python 3.10+ (Verified on Python 3.14.3 — uses `sounddevice` + `numpy`, no PyAudio C build required)
- Windows 10/11

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Configure API Keys
Copy `.env.example` to `.env`:
```bash
copy .env.example .env
```
Add your keys in `.env`:
```ini
GEMINI_API_KEY=your_gemini_api_key_here
SARVAM_API_KEY=your_sarvam_api_key_here
```

*(Optional)* Configure OpenAI, Anthropic, or SMTP credentials in `.env`, and adjust desktop automation toggles in `config/desktop_access.json`.

---

## 🚀 Running Jarvis

Launch Jarvis via the batch script:
```bash
run.bat
```
Or run directly:
```bash
python main.py
```

Click **"⟡ ACTIVATE NEURAL LINK"** or use voice commands to start listening.

---

## 🎙️ Key Voice Commands

| Category | Example Commands |
| :--- | :--- |
| **Local RAG & File Indexing** | *"Jarvis, scan my drives"*, *"Scan disks C D E"*, *"Scan drive E"*, *"RAG status"*, *"Search my files for neural network"*, *"Ask my documents what are the core features of Jarvis"* |
| **Proactive Briefing** | *"Jarvis, give me a briefing"*, *"Where did we leave off last time?"*, *"What was I doing?"*, *"See my screen"* |
| **Laptop Auto-Start** | *"Jarvis, enable autostart"*, *"Jarvis, disable autostart"*, *"Is autostart enabled?"* |
| **Conversation Memory** | *"Jarvis, what was our previous conversation?"*, *"What did we talk about earlier?"*, *"Jarvis, remember that my project is Jarvis"*, *"What do you remember about me?"*, *"Forget our previous conversation"* |
| **Screen Reading** | *"Jarvis, read all over screen"*, *"What is on my screen?"*, *"Read the invoice on my screen"* |
| **Auto-Typing** | *"Jarvis, type Hello world"*, *"Jarvis, write text We are ready for the meeting"* |
| **AI Composition** | *"Jarvis, type an apology email for being late"*, *"Jarvis, write a formal invoice message"* |
| **Messaging** | *"Jarvis, write text to Alex saying I have completed the task"* |
| **Email & Invoices** | *"Jarvis, send mail about invoices to client"*, *"Jarvis, send email to boss about project update"* |
| **System Info** | *"Jarvis, battery status"*, *"Jarvis, system info"*, *"Jarvis, weather in London"* |
| **Controls** | *"Jarvis, increase brightness"*, *"Jarvis, take a screenshot"*, *"Jarvis, goodbye"* |

---

## 🧪 System Diagnostics
Run full diagnostics without microphone input:
```bash
python test_system.py
```
