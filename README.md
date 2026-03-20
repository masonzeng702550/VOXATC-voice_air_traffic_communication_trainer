# ATC Practice Platform

An AI-powered Air Traffic Control communication practice platform. Practice realistic radio communications with an AI ATC controller using voice input and output.

## Features

- **Voice-based ATC communication** — Hold PTT (Push-to-Talk) to transmit, hear ATC respond with realistic synthesized voice
- **Real-time ATIS** — Streams live ATIS audio from Songshan Airport and parses runway/weather information
- **Airport map awareness** — AI analyzes the taxiway map to give accurate taxi instructions with correct taxiway names
- **Departure & Arrival scenarios** — Full procedure flow from pushback to handoff (departure) or approach to parking (arrival)
- **NPC traffic** — Configurable AI-generated radio traffic from other aircraft on frequency (0–5 NPC aircraft)
- **ICAO phraseology** — ATC uses NATO phonetic alphabet, standard ICAO number pronunciation, and proper radiotelephony
- **Radio management** — Active/standby frequency swap, squawk code input, frequency list with ATIS toggle
- **Session scoring** — End-of-session performance evaluation with category scores and improvement suggestions
- **Prompt injection protection** — Input sanitization and output validation for safe AI interactions

## Supported Airports

| ICAO | Airport | Status |
|------|---------|--------|
| RCSS | Songshan Airport (松山機場) | Available |
| RCTP | Taoyuan Airport (桃園機場) | Coming Soon |
| RCKH | Kaohsiung Airport (高雄機場) | Coming Soon |

## Tech Stack

- **Backend**: Python / Flask
- **AI**: Google Gemini API (`gemini-2.5-flash` for STT & chat, `gemini-2.5-flash-preview-tts` for TTS)
- **Frontend**: Vanilla JavaScript, CSS (dark aviation theme)
- **Deployment**: Vercel Serverless Functions

## Prerequisites

- Python 3.12+
- A [Google Gemini API key](https://aistudio.google.com/apikey)
- `ffmpeg` installed (for ATIS stream recording)

## Setup

1. **Clone the repository**

   ```bash
   git clone https://github.com/YOUR_USERNAME/atc-practice.git
   cd atc-practice
   ```

2. **Install dependencies**

   ```bash
   pip install -r requirements.txt
   ```

3. **Run locally**

   ```bash
   FLASK_APP=api/index.py flask run --port 5001
   ```

4. **Open in browser**

   Navigate to `http://localhost:5001`, enter your Gemini API key, select an airport, and start practicing.

## Deploy to Vercel

The project includes `vercel.json` for one-click deployment:

```bash
vercel deploy
```

## Project Structure

```
├── api/
│   └── index.py                 # Vercel serverless entry point
├── app/
│   ├── __init__.py              # Flask app factory
│   ├── routes.py                # API endpoints & page routes
│   ├── modules/
│   │   ├── gemini_service.py    # Gemini API: STT, TTS, ATC chat, scoring, ATIS
│   │   ├── injection_filter.py  # Prompt injection detection & sanitization
│   │   └── session_manager.py   # In-memory session management
│   ├── static/
│   │   ├── css/style.css        # Dark aviation theme
│   │   ├── js/main.js           # Frontend: PTT, radio, audio playback, NPC scheduling
│   │   └── images/              # Airport taxiway maps
│   └── templates/
│       ├── index.html           # Home page: API key, airport selection
│       └── practice.html        # Practice session: map, radio, transcript
├── requirements.txt
└── vercel.json
```

## How It Works

1. **Session start** — The backend records 90s of live ATIS audio and analyzes the airport taxiway map image using Gemini
2. **Voice transmission** — Browser records audio via MediaRecorder API, sends to backend
3. **STT → AI → TTS** — Gemini transcribes pilot audio → generates ATC response with conversation context → synthesizes voice reply
4. **NPC traffic** — Other aircraft messages are scheduled at random 3–15s intervals for realistic radio ambiance
5. **Scoring** — On session end, Gemini evaluates phraseology accuracy, readback correctness, frequency management, and procedure completeness

## Frequencies (RCSS)

| Frequency | Position |
|-----------|----------|
| 118.1 MHz | Tower |
| 121.9 MHz | Ground |
| 119.7 MHz | Approach (Songshan) |
| 128.5 MHz | Approach (Taobei) |

## License

MIT
