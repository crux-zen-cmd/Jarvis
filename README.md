# J.A.R.V.I.S — Neural Interface & AI PC Assistant

Jarvis is a voice-controlled, multimodal PC assistant equipped with a futuristic sci-fi GUI, screen intelligence, auto-dictation, and automated email/invoice dispatch.

---

## ✨ Features

- **Futuristic Sci-Fi Interface**: Animated waveform visualizer, particle systems, rotating holographic rings, dynamic HUD, and real-time system resource metrics.
- **Persistent Conversation Memory**: Remembers past conversations, follow-up context across multi-turn dialogues, and personal user facts even after application restarts (`data/memory.json`).
- **Multi-Directory RAG Knowledge Base**: Indexes personal files, documents, and code across local disks `C:`, `D:`, and `E:` with smart exclusions, SQLite FTS5 full-text search, dense vector embeddings (`gemini-embedding-001`), and grounded AI responses with citations (`data/jarvis_rag.db`).
- **Screen Intelligence (Vision)**: Reads and understands everything on your display using Google Gemini Vision (`gemini-3.5-flash-lite` / `gemini-3.8-flash`). Extracts invoices, documents, text, and active windows.
- **Auto-Typing & Dictation**: Dictate text directly into your cursor position in any desktop app, browser, or code editor with instant clipboard typing.
- **AI Text Composition**: Ask Jarvis to compose emails, replies, or notes and type them into your focused window.
- **Invoice & Email Dispatch**: Scans your screen or local storage (`Downloads`, `Desktop`, `Documents`) for recent invoices, drafts itemized emails, and dispatches via SMTP or one-click Gmail webmail.
- **Voice Control & Audio Feedback**: Hands-free voice recognition with customizable speech synthesis.
- **System Diagnostics**: Built-in self-testing utility for API keys, models, speech engine, and hardware sensors.

---

## 🛠️ Setup & Installation

### 1. Prerequisites
- Python 3.10+ (Tested on Python 3.11)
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
Add your **Google Gemini API Key** (from [Google AI Studio](https://aistudio.google.com/app/apikey)) to `.env`:
```ini
GEMINI_API_KEY=your_gemini_api_key_here
```

*(Optional)* You can also configure OpenAI, Anthropic, or SMTP email credentials in `.env`.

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
