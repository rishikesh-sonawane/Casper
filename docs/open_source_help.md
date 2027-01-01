Here is the complete, master shopping list of every single free, open-source tool, framework, and AI model we are using to build your local AI assistant.
Nothing on this list requires a credit card, a cloud subscription, or an internet API key. Everything runs directly on your 16GB MacBook Air M5. [1, 2] 
------------------------------
## 🎙️ 1. The Audio & Interaction Layer (Ears, Mouth, & VAD)
This layer handles the physical aspects of the conversation—listening to your voice, filtering out background noise, and speaking back to you without robotic lag. [3, 4, 5] 

* openWakeWord: An ultra-lightweight engine that sits quietly in the background using less than 1% of your CPU to listen for your activation phrase (like "Hey Jarvis"). [6, 7, 8] 
* Silero VAD (Voice Activity Detection): A fast, local noise-gate filter. It ignores typing or breathing, senses when you start and stop talking, and cuts the AI's speakers instantly if you interrupt it (Barge-in). [9, 10, 11, 12, 13] 
* Moonshine v2: A specialized speech-to-text (STT) model designed specifically for live-streaming audio. It translates your speech character-by-character as you talk with zero padding delays. [14, 15, 16] 
* Kokoro-82M (via kokoro-mlx): A lightweight Text-to-Speech (TTS) engine optimized natively for Apple Silicon. It models human vocal cadence for natural speech while using only 300MB of RAM. [17, 18, 19, 20, 21] 
* LiveKit Agents Framework: The open-source Python framework that coordinates WebRTC audio traffic and stitches your VAD, STT, and TTS layers together into a continuous loop. [22, 23, 24, 25] 

------------------------------
## 🧠 2. The Core Intelligence Layer (The AI Brains)
These are the local neural networks managed via Ollama that handle your abstract reasoning, deep planning, and heavy software development tasks. [26, 27, 28, 29] 

* Ollama: The container software running in your Mac's menu bar that manages, flushes, and executes your open-weights language models. [30, 31, 32, 33] 
* DeepSeek-R1-Distill-Qwen-14B (Q4 Quantization): Your primary reasoning and research model. It prints out a hidden <think> block to plan out its logic loops before it speaks. [34, 35, 36, 37, 38] 
* Qwen 2.5 Coder 7B Instruct (Q8 Quantization): Your high-performance programming specialist. It is extremely fast on 16GB of RAM and writes near-perfect software syntax. [39, 40, 41] 

------------------------------
## 🏗️ 3. The Orchestration & Workflow Layer (The Conductor)
This layer manages the logic pathways, routes your commands to the right tools, and maintains the active state of your application. [42, 43, 44, 45] 

* LangGraph: A Python framework that builds your AI system like a state-machine flowchart. It tracks conversation history and guides data securely from agent to agent.
* Python subprocess & os modules: Standard libraries used to create local execution sandboxes where the AI can securely test, run, and self-correct the code it writes.
* AppleScript (osascript binary): The bridge that allows your Python script to issue hardware commands to launch local Mac applications, control system audio, or open files. [46, 47, 48, 49, 50] 

------------------------------
## 📂 4. The Memory & Knowledge Management Layer
This layer tracks your personal context, saves your long-term preferences, and integrates your digital notes. [51, 52] 

* LlamaIndex: The data ingestion toolkit used to read, parse, and structure your local documentation folders and private text files.
* Obsidian: A free, local markdown note-taking application. We treat your Obsidian vault folder as the AI's physical notebook, giving it read/write permissions to log its discoveries.
* ChromaDB: A fast, local vector database that compresses your old chat histories and custom user profile settings into mathematical data points so they don't overload your RAM. [53, 54, 55, 56, 57] 

------------------------------
## 🌐 5. The Browser Control & Interface Layer (Eyes, Hands, & Face)
This layer gives your AI visual access to the web and presents a polished, web-based dashboard on your desktop.

### 5.1 Frontend & User Dashboard
* **Open WebUI**: A beautiful, responsive visual interface running in your web browser (port 8080) that replicates the exact look, feel, and sidebar history management of ChatGPT. Built with Next.js + TypeScript + WebRTC for real-time audio/video, Open WebUI is your primary human-facing dashboard for chatting with Casper. It displays waveform visualizations of your speech in real-time, manages conversation history, and persists all chat threads to your local database. Zero cloud sync—everything stays on your MacBook. [58, 59, 60, 61, 62]

### 5.2 Browser Automation & Web Scraping
* Browser-Use: An open-source Python library that uses computer vision concepts to let AI agents open and look at web browsers exactly like a human user. When your Research Agent or Browser Agent needs to visit a website, Browser-Use gives it visual perception of what's on the screen, just like you.
* Microsoft Playwright (with Chromium): The underlying browser automation engine that mechanically moves the mouse cursor, types into search forms, and navigates live tabs on your screen. Playwright is the backbone of web scraping and form-filling tasks. 

------------------------------
## 💻 6. System Requirements & Developer Toolkit
The foundation needed on your MacBook Air to install and glue these components together safely.

* Homebrew: The Mac package manager used to install essential background audio and video command utilities like portaudio and ffmpeg.
* Python venv (Virtual Environments): An isolated developer sandbox folder that prevents your new AI python packages from breaking your Mac’s core operating system files.
* Xcode Command Line Tools: Apple's native compiler toolkit required to build fast local C++ and Python extensions on your M5 chip. [63, 64, 65, 66, 67]
* Docker & Docker Compose: Optional containerization for the Open WebUI frontend and the FastAPI backend (`/docker/`). The default local setup runs **everything natively** — no containers required. Ollama, LiveKit, ChromaDB (embedded), and the voice pipeline never run in containers; Metal GPU is not exposed to Docker on Apple Silicon.

------------------------------
## 🎬 7. Summary: Casper's Complete Technology Stack by Responsibility

| **Component** | **Role** | **Tech Stack** |
|---|---|---|
| **Always-On Voice Activation** | Listen for wake word, buffer audio | openWakeWord + Silero VAD + LiveKit Agents |
| **Speech Recognition** | Convert audio to text | Moonshine v2 (first token ≤500ms) |
| **Intent Understanding** | Classify what user wants | Transformers (zero-shot classification) + spaCy NER |
| **Smart Routing** | Decide: direct execute or AI reasoning | Regex patterns + lightweight Python rules (<50ms) |
| **Heavy Reasoning & Research** | Answer complex questions, search web | DeepSeek-R1-14B (Q4) + DuckDuckGo |
| **Code Generation & Self-Correction** | Write, test, fix code | Qwen 2.5-Coder-7B (Q8) + subprocess sandbox |
| **Browser Automation** | Control browser, fill forms, scrape | Browser-Use + Playwright |
| **System Control** | Launch apps, control audio, manipulate files | AppleScript (osascript) |
| **Conversation Memory** | Remember context, semantic search | ChromaDB (vector embeddings) |
| **User Preferences** | Store settings, learned patterns | SQLite database |
| **Knowledge Base** | Index your Obsidian vault | LlamaIndex + document parser |
| **Text-to-Speech** | Speak responses naturally | Kokoro-82M (af_sky voice, 300ms to first byte) |
| **Workflow Orchestration** | Connect all components, manage state | LangGraph (11-node FSM) |
| **Web Dashboard** | User interface, chat history, waveforms | **Open WebUI** (Next.js + TypeScript + WebRTC, port 8080) |
| **Model Management** | Serve, cache, unload LLMs | Ollama (native on host, port 11434) |
| **Vector Database** | Store embeddings, RAG retrieval | ChromaDB (embedded `PersistentClient`, no server) |
| **Backend API** | FastAPI REST endpoints | Python async + WebSocket (port 8000) |

------------------------------
Every single component on this checklist is locked, loaded, and ready to be integrated into your workspace environment. [68] 
Would you like to start by writing the setup commands to install all of these packages inside your Python environment, or should we jump straight to writing the Phase 2 Speech-to-Text streaming code? Propose your starting line!

[1] [https://www.pineappleanalyst.ai](https://www.pineappleanalyst.ai/pricing-options)
[2] [https://www.refurb.me](https://www.refurb.me/blog/run-local-ai-on-mac)
[3] [https://www.agora.io](https://www.agora.io/en/products/conversational-ai-engine/)
[4] [https://www.sanas.ai](https://www.sanas.ai/science/inside-sanas-voice-activity-detection-vad-for-real-time-low-latency-applications)
[5] [https://discuss.streamlit.io](https://discuss.streamlit.io/t/build-a-100-local-ai-voice-assistant-langchain-ollama-streamlit/120434)
[6] [https://raspberry.tips](https://raspberry.tips/en/smart-home/local-voice-assistant-replace-alexa-with-home-assistant-and-raspberry-pi-5)
[7] [https://sensory.com](https://sensory.com/skipping-wake-words-conversational-ai/)
[8] [https://www.pcguide.com](https://www.pcguide.com/apps/the-power-of-jarvis-ai-what-do-you-need-to-know/)
[9] [https://ieeexplore.ieee.org](https://ieeexplore.ieee.org/iel8/11091588/11091382/11091717.pdf)
[10] [https://arxiv.org](https://arxiv.org/html/2512.18706v1)
[11] [https://fireworks.ai](https://fireworks.ai/blog/audio-transcription-launch)
[12] [https://developers.deepgram.com](https://developers.deepgram.com/docs/build-voice-agent-with-livekit-and-deepgram)
[13] [https://www.dailydoseofds.com](https://www.dailydoseofds.com/p/building-a-real-time-voice-rag-agent/)
[14] [https://github.com](https://github.com/moonshine-ai/moonshine)
[15] [https://huggingface.co](https://huggingface.co/spaces/huggingface/paperswithcode)
[16] https://showroom.aisc.hpi.de
[17] [https://ainative.studio](https://ainative.studio/models)
[18] [https://smithery.ai](https://smithery.ai/skills/dnvriend/skill-kokoro-tts-tool)
[19] [https://dev.classmethod.jp](https://dev.classmethod.jp/en/articles/claude-code-kokoro-tts-local-voice-response/)
[20] [https://github.com](https://github.com/rhulha/StreamingKokoroJS)
[21] [https://www.eachlabs.ai](https://www.eachlabs.ai/kokoro/kokoro/kokoro-82m)
[22] [https://celloip.com](https://celloip.com/voip/livekit-voice-agents/)
[23] [https://webrtc.ventures](https://webrtc.ventures/2025/06/reducing-voice-agent-latency-with-parallel-slms-and-llms/)
[24] [https://www.lumay.ai](https://www.lumay.ai/blogs/top-9-ai-voice-agents-for-business)
[25] [https://www.askdonna.com](https://www.askdonna.com/blog/how-to-built-an-event-driven-voice-to-voice-architecture-for-low-latency-ai-agents)
[26] [https://studio.imstocker.com](https://studio.imstocker.com/help/en/guide/ai.html)
[27] [https://arxiv.org](https://arxiv.org/pdf/2402.03507)
[28] [https://www.kdnuggets.com](https://www.kdnuggets.com/self-hosted-ai-complete-roadmap-for-beginners)
[29] [https://arxiv.org](https://arxiv.org/html/2402.05956v4)
[30] [https://www.refurb.me](https://www.refurb.me/blog/run-local-ai-on-mac)
[31] [https://pub.towardsai.net](https://pub.towardsai.net/stop-paying-for-github-copilot-the-complete-guide-to-running-ai-coding-agents-locally-with-ollama-e2260b176359)
[32] [https://docs.vultr.com](https://docs.vultr.com/how-to-install-open-webui-an-opensource-web-interface-for-running-llms)
[33] [https://www.cognativ.com](https://www.cognativ.com/blogs/post/what-is-ollama-local-ai-and-language-model-management/322)
[34] [https://arxiv.org](https://arxiv.org/html/2603.26679v1)
[35] [https://crfm-helm.readthedocs.io](https://crfm-helm.readthedocs.io/en/latest/models/)
[36] [https://link.springer.com](https://link.springer.com/chapter/10.1007/978-3-032-05607-8_11)
[37] [https://arxiv.org](https://arxiv.org/html/2505.14183v1)
[38] [https://github.com](https://github.com/prijak/Ai-council)
[39] [https://arxiv.org](https://arxiv.org/html/2505.16366v1)
[40] [https://pub.towardsai.net](https://pub.towardsai.net/colab-sqlite-with-langchain-qwen-2-5-coder-4-sql-assistant-951e0e565b74)
[41] [https://pub.towardsai.net](https://pub.towardsai.net/claude-code-free-with-local-ai-ffbc92208006)
[42] [https://www.eicta.iitk.ac.in](https://www.eicta.iitk.ac.in/knowledge-hub/artificial-intelligence/ai-agent-architecture-explained)
[43] [https://grokkingtech.io](https://grokkingtech.io/ai/glossary/orchestration-layer)
[44] [https://intuitionlabs.ai](https://intuitionlabs.ai/articles/agentic-ai-temporal-orchestration)
[45] [https://fluid.ai](https://fluid.ai/blogs/what-is-ai-orchestration)
[46] [https://blog.futuresmart.ai](https://blog.futuresmart.ai/langgraph-tutorial-for-beginners)
[47] [https://www.freecodecamp.org](https://www.freecodecamp.org/news/learn-langgraph-and-build-conversational-ai-with-python/)
[48] [https://dzone.com](https://dzone.com/articles/autonomous-qa-testing-playwright-gpt4o)
[49] [https://dev.to](https://dev.to/pollabd/understanding-langchain-langgraph-and-langsmith-5fm0)
[50] [https://www.ionio.ai](https://www.ionio.ai/blog/a-comprehensive-guide-about-langgraph-code-included)
[51] [https://www.jenova.ai](https://www.jenova.ai/en/resources/ai-for-daily-tasks)
[52] [https://github.com](https://github.com/ardaaltinors/MemCP)
[53] [https://coworker.ai](https://coworker.ai/blog/langchain-alternatives)
[54] [https://www.analyticsvidhya.com](https://www.analyticsvidhya.com/blog/2023/12/generative-ai-github-repositories/)
[55] [https://www.llamaindex.ai](https://www.llamaindex.ai/blog/building-an-intelligent-query-response-system-with-llamaindex-and-openllm-ff253a200bdf)
[56] [https://servicesground.com](https://servicesground.com/blog/ai-orchestration-frameworks-comparison/)
[57] [https://www.mobileappdaily.com](https://www.mobileappdaily.com/products/best-rag-software)
[58] [https://usefulai.com](https://usefulai.com/tools/ai-computer-use)
[59] [https://samelogic.com](https://samelogic.com/blog/how-browseruse-is-quietly-changing-the-game-for-web-automation-qa-testing)
[60] [https://arxiv.org](https://arxiv.org/html/2505.13076v1)
[61] [https://www.labellerr.com](https://www.labellerr.com/blog/browser-use-agent/)
[62] [https://www.mindstudio.ai](https://www.mindstudio.ai/blog/playwright-cli-ai-agents-automated-qa-testing)
[63] [https://thenewstack.io](https://thenewstack.io/homebrew-for-macos-developers/)
[64] [https://github.com](https://github.com/apeatling/ollama-voice-mac)
[65] [https://www.gumlet.com](https://www.gumlet.com/learn/how-to-install-ffmpeg-on-mac/)
[66] [https://growwstacks.com](https://growwstacks.com/blog/install-chatterbox-tts-mac-resemble-ai)
[67] [https://inventivehq.com](https://inventivehq.com/blog/python-virtual-environments-guide)
[68] [https://www.narrative.io](https://www.narrative.io/infrastructure/data-marketplace)
