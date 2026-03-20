import logging
import os
import subprocess
import threading
import uuid

from flask import (
    Blueprint,
    current_app,
    jsonify,
    render_template,
    request,
    send_from_directory,
)

from app.modules.gemini_service import (
    analyze_airport_map,
    generate_atc_response,
    generate_multi_speaker_tts,
    generate_scoring,
    generate_tts_audio,
    pcm_to_wav,
    transcribe_atis,
    transcribe_audio,
)
from app.modules.injection_filter import (
    check_injection,
    check_output,
    sanitize_input,
    validate_frequency,
    validate_squawk,
)
from app.modules.session_manager import SessionManager

logger = logging.getLogger(__name__)

bp = Blueprint("main", __name__)

session_mgr = SessionManager()

VALID_AIRPORTS = ["RCSS"]
VALID_SCENARIOS = ["departure", "arrival"]


# ---------------------------------------------------------------------------
# Helper: background airport map analysis
# ---------------------------------------------------------------------------

# Cache analyzed map per airport so we only call Gemini once
_airport_layout_cache = {}


def _analyze_map_background(session_id, airport, api_key):
    """Analyze airport taxiway map and store layout in session."""
    try:
        # Check cache first
        if airport in _airport_layout_cache:
            session = session_mgr.get_session(session_id)
            if session is not None:
                session["airport_layout"] = _airport_layout_cache[airport]
                logger.info("Airport layout loaded from cache for session %s", session_id)
            return

        # Find map image
        map_path = os.path.join(
            os.path.dirname(__file__), "static", "images", f"{airport}-taxiway-map.png"
        )
        if not os.path.exists(map_path):
            logger.warning("No taxiway map found at %s", map_path)
            return

        with open(map_path, "rb") as f:
            image_data = f.read()

        layout = analyze_airport_map(image_data, api_key, airport)

        # Cache it
        _airport_layout_cache[airport] = layout

        session = session_mgr.get_session(session_id)
        if session is not None:
            session["airport_layout"] = layout
            logger.info("Airport layout analyzed for session %s", session_id)

    except Exception:
        logger.exception("Error analyzing airport map for session %s", session_id)


# ---------------------------------------------------------------------------
# Helper: background ATIS recording
# ---------------------------------------------------------------------------

def _record_atis_background(session_id, stream_url, api_key):
    """Record ATIS from a live stream, transcribe it, and attach to session."""
    tmp_dir = "/tmp"
    atis_path = os.path.join(tmp_dir, f"{session_id}_atis.mp3")

    try:
        # Record 90 seconds of the ATIS stream with ffmpeg
        cmd = [
            "ffmpeg", "-y",
            "-i", stream_url,
            "-t", "90",
            "-acodec", "libmp3lame",
            atis_path,
        ]
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=120,
        )

        if result.returncode != 0:
            logger.error("ffmpeg ATIS recording failed: %s", result.stderr.decode(errors="replace"))
            return

        with open(atis_path, "rb") as f:
            audio_bytes = f.read()

        atis_text = transcribe_atis(audio_bytes, api_key)

        session = session_mgr.get_session(session_id)
        if session is not None:
            session["atis_info"] = {
                "status": "ready",
                "text": atis_text,
                "audio_file": atis_path,
            }
            logger.info("ATIS ready for session %s", session_id)

    except Exception:
        logger.exception("Error recording/transcribing ATIS for session %s", session_id)


# ---------------------------------------------------------------------------
# Page routes
# ---------------------------------------------------------------------------

@bp.route("/")
def index():
    return render_template("index.html")


@bp.route("/practice")
def practice():
    return render_template(
        "practice.html",
        airport=request.args.get("airport", ""),
        scenario=request.args.get("scenario", ""),
        traffic_density=request.args.get("traffic_density", ""),
        callsign=request.args.get("callsign", ""),
        flight_number=request.args.get("flight_number", ""),
    )


# ---------------------------------------------------------------------------
# API routes
# ---------------------------------------------------------------------------

@bp.route("/api/start_session", methods=["POST"])
def start_session():
    try:
        data = request.get_json(silent=True)
        if not data:
            return jsonify({"error": "Invalid or missing JSON body"}), 400

        required_fields = ["api_key", "airport", "scenario", "traffic_density", "callsign", "flight_number"]
        missing = [f for f in required_fields if f not in data or data[f] is None]
        if missing:
            return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400

        api_key = data["api_key"]
        airport = data["airport"]
        scenario = data["scenario"]
        callsign = data["callsign"]
        flight_number = data["flight_number"]

        try:
            traffic_density = int(data["traffic_density"])
        except (ValueError, TypeError):
            return jsonify({"error": "traffic_density must be an integer"}), 400

        if airport not in VALID_AIRPORTS:
            return jsonify({"error": f"Invalid airport. Must be one of: {VALID_AIRPORTS}"}), 400

        if scenario not in VALID_SCENARIOS:
            return jsonify({"error": f"Invalid scenario. Must be one of: {VALID_SCENARIOS}"}), 400

        if traffic_density < 0 or traffic_density > 5:
            return jsonify({"error": "traffic_density must be between 0 and 5"}), 400

        session_id = session_mgr.create_session(
            api_key=api_key,
            airport=airport,
            scenario=scenario,
            traffic_density=traffic_density,
            callsign=callsign,
            flight_number=flight_number,
        )

        # Start airport map analysis in the background
        map_thread = threading.Thread(
            target=_analyze_map_background,
            args=(session_id, airport, api_key),
            daemon=True,
        )
        map_thread.start()

        # Start ATIS recording in the background
        atis_urls = current_app.config.get("ATIS_URLS", {})
        stream_url = atis_urls.get(airport)
        if stream_url:
            thread = threading.Thread(
                target=_record_atis_background,
                args=(session_id, stream_url, api_key),
                daemon=True,
            )
            thread.start()

        return jsonify({
            "session_id": session_id,
            "status": "recording_atis",
            "message": "Recording ATIS...",
        })

    except Exception:
        logger.exception("Error in start_session")
        return jsonify({"error": "Internal server error"}), 500


@bp.route("/api/initial_contact", methods=["POST"])
def initial_contact():
    """Generate ATC initial contact for arrival scenarios."""
    try:
        data = request.get_json(silent=True)
        if not data:
            return jsonify({"error": "Invalid or missing JSON body"}), 400

        session_id = data.get("session_id")
        api_key = data.get("api_key")

        if not session_id or not api_key:
            return jsonify({"error": "session_id and api_key are required"}), 400

        session = session_mgr.get_session(session_id)
        if session is None:
            return jsonify({"error": "Session not found"}), 404

        session_config = {
            "airport": session.get("airport"),
            "scenario": session.get("scenario"),
            "traffic_density": session.get("traffic_density"),
            "callsign": session.get("callsign"),
            "flight_number": session.get("flight_number"),
        }
        atis_info = session.get("atis_info")

        # Generate ATC initial contact (no user message - ATC initiates)
        atc_result = generate_atc_response(
            api_key=api_key,
            conversation_history=[],
            user_message="[SYSTEM: This is an arrival scenario. You are Approach control. "
                         "Initiate first contact with the pilot. Identify radar contact, "
                         "assign altitude, give QNH, and state expected approach/runway. "
                         "Do NOT wait for pilot to call first.]",
            frequency="119.7",
            squawk_code="1200",
            session_config=session_config,
            atis_info=atis_info,
            airport_layout=session.get("airport_layout"),
        )

        reply = atc_result.get("reply", "")
        npc_messages = atc_result.get("npc_messages", [])

        reply = check_output(reply)
        session_mgr.add_message(session_id, role="atc", message=reply)

        # Generate TTS for initial contact
        reply_audio_url = None
        try:
            pcm_data = generate_tts_audio(reply, api_key)
            wav_data = pcm_to_wav(pcm_data)
            wav_filename = f"{session_id}_{uuid.uuid4().hex}.wav"
            wav_path = os.path.join("/tmp", wav_filename)
            with open(wav_path, "wb") as wf:
                wf.write(wav_data)
            reply_audio_url = f"/api/audio/{wav_filename}"
        except Exception:
            logger.exception("Error generating TTS for initial contact")

        # Generate TTS for NPC messages
        for i, npc in enumerate(npc_messages):
            try:
                npc_text = npc.get("message", "")
                npc_pcm = generate_tts_audio(npc_text, api_key, voice_name="Puck")
                npc_wav = pcm_to_wav(npc_pcm)
                npc_filename = f"{session_id}_npc_{i}_{uuid.uuid4().hex}.wav"
                npc_path = os.path.join("/tmp", npc_filename)
                with open(npc_path, "wb") as wf:
                    wf.write(npc_wav)
                npc["audio_url"] = f"/api/audio/{npc_filename}"
            except Exception:
                logger.exception("Error generating TTS for NPC message %d", i)
                npc["audio_url"] = None

        return jsonify({
            "reply": reply,
            "reply_audio_url": reply_audio_url,
            "npc_messages": npc_messages,
        })

    except Exception:
        logger.exception("Error in initial_contact")
        return jsonify({"error": "Internal server error"}), 500


@bp.route("/api/send_message", methods=["POST"])
def send_message():
    try:
        session_id = request.form.get("session_id")
        api_key = request.form.get("api_key")
        active_frequency = request.form.get("active_frequency")
        squawk_code = request.form.get("squawk_code")

        if not session_id or not api_key:
            return jsonify({"error": "session_id and api_key are required"}), 400

        if "audio" not in request.files:
            return jsonify({"error": "No audio file provided"}), 400

        # Retrieve session
        session = session_mgr.get_session(session_id)
        if session is None:
            # Try to reconstruct from request data
            try:
                session = session_mgr.import_session(session_id, request.form)
            except Exception:
                return jsonify({"error": "Session not found"}), 404

        if session is None:
            return jsonify({"error": "Session not found"}), 404

        # Validate frequency and squawk
        if not validate_frequency(active_frequency):
            return jsonify({"error": f"Invalid frequency: {active_frequency}"}), 400

        if not validate_squawk(squawk_code):
            return jsonify({"error": f"Invalid squawk code: {squawk_code}"}), 400

        # Read audio file
        audio_file = request.files["audio"]
        audio_bytes = audio_file.read()

        # Transcribe user audio
        user_transcript = transcribe_audio(audio_bytes, api_key)

        # Injection check on user input
        if check_injection(user_transcript):
            logger.warning("Injection detected in session %s", session_id)
            default_reply = "Roger, standby."
            return jsonify({
                "user_transcript": user_transcript,
                "reply": default_reply,
                "reply_audio_url": None,
                "npc_messages": [],
                "is_frequency_correct": True,
            })

        # Sanitize input
        sanitized_message = sanitize_input(user_transcript)

        # Build context from session
        conversation_history = session.get("conversation_history", [])
        session_config = {
            "airport": session.get("airport"),
            "scenario": session.get("scenario"),
            "traffic_density": session.get("traffic_density"),
            "callsign": session.get("callsign"),
            "flight_number": session.get("flight_number"),
        }
        atis_info = session.get("atis_info")

        # Generate ATC response
        atc_result = generate_atc_response(
            api_key=api_key,
            conversation_history=conversation_history,
            user_message=sanitized_message,
            frequency=active_frequency,
            squawk_code=squawk_code,
            session_config=session_config,
            atis_info=atis_info,
            airport_layout=session.get("airport_layout"),
        )

        reply = atc_result.get("reply", "")
        npc_messages = atc_result.get("npc_messages", [])
        is_frequency_correct = atc_result.get("is_frequency_correct", True)

        # Check output for injection / policy violations
        reply = check_output(reply)

        # Update conversation history
        session_mgr.add_message(session_id, role="pilot", message=sanitized_message)
        session_mgr.add_message(session_id, role="atc", message=reply)

        # Generate TTS audio for the main ATC reply
        reply_audio_url = None
        try:
            pcm_data = generate_tts_audio(reply, api_key)
            wav_data = pcm_to_wav(pcm_data)
            wav_filename = f"{session_id}_{uuid.uuid4().hex}.wav"
            wav_path = os.path.join("/tmp", wav_filename)
            with open(wav_path, "wb") as wf:
                wf.write(wav_data)
            reply_audio_url = f"/api/audio/{wav_filename}"
        except Exception:
            logger.exception("Error generating TTS for ATC reply")

        # Generate TTS audio for NPC messages
        for i, npc in enumerate(npc_messages):
            try:
                npc_text = npc.get("message", "")
                npc_pcm = generate_tts_audio(npc_text, api_key, voice_name="Puck")
                npc_wav = pcm_to_wav(npc_pcm)

                npc_filename = f"{session_id}_npc_{i}_{uuid.uuid4().hex}.wav"
                npc_path = os.path.join("/tmp", npc_filename)
                with open(npc_path, "wb") as wf:
                    wf.write(npc_wav)
                npc["audio_url"] = f"/api/audio/{npc_filename}"
            except Exception:
                logger.exception("Error generating TTS for NPC message %d", i)
                npc["audio_url"] = None

        return jsonify({
            "user_transcript": user_transcript,
            "reply": reply,
            "reply_audio_url": reply_audio_url,
            "npc_messages": npc_messages,
            "is_frequency_correct": is_frequency_correct,
        })

    except Exception:
        logger.exception("Error in send_message")
        return jsonify({"error": "Internal server error"}), 500


@bp.route("/api/audio/<filename>")
def serve_audio(filename):
    try:
        return send_from_directory("/tmp", filename, mimetype="audio/wav")
    except Exception:
        logger.exception("Error serving audio file %s", filename)
        return jsonify({"error": "Audio file not found"}), 404


@bp.route("/api/end_session", methods=["POST"])
def end_session():
    try:
        data = request.get_json(silent=True)
        if not data:
            return jsonify({"error": "Invalid or missing JSON body"}), 400

        session_id = data.get("session_id")
        api_key = data.get("api_key")

        if not session_id or not api_key:
            return jsonify({"error": "session_id and api_key are required"}), 400

        session = session_mgr.get_session(session_id)
        if session is None:
            return jsonify({"error": "Session not found"}), 404

        conversation_history = session.get("conversation_history", [])
        session_config = {
            "airport": session.get("airport"),
            "scenario": session.get("scenario"),
            "callsign": session.get("callsign"),
        }

        scoring = generate_scoring(api_key, conversation_history, session_config)

        session_mgr.delete_session(session_id)

        return jsonify({
            "total_score": scoring.get("total_score"),
            "categories": scoring.get("categories"),
            "suggestions": scoring.get("suggestions"),
            "conversation_log": scoring.get("conversation_log"),
        })

    except Exception:
        logger.exception("Error in end_session")
        return jsonify({"error": "Internal server error"}), 500


@bp.route("/api/atis_status/<session_id>")
def atis_status(session_id):
    try:
        session = session_mgr.get_session(session_id)
        if session is None:
            return jsonify({"error": "Session not found"}), 404

        atis_info = session.get("atis_info")
        if atis_info and atis_info.get("status") == "ready":
            return jsonify(atis_info)

        return jsonify({"status": "recording"})

    except Exception:
        logger.exception("Error checking ATIS status for session %s", session_id)
        return jsonify({"error": "Internal server error"}), 500


@bp.route("/api/health")
def health():
    return jsonify({"status": "ok"})
