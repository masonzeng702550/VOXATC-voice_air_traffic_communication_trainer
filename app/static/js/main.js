/* ==========================================================================
   ATC Practice Platform - Frontend JavaScript
   ========================================================================== */

(function () {
    'use strict';

    var state = {
        sessionId: null,
        apiKey: localStorage.getItem('gemini_api_key') || '',
        airport: null,
        scenario: null,
        trafficDensity: 0,
        callsign: null,
        flightNumber: null,
        activeFrequency: '121.9',
        standbyFrequency: '118.1',
        squawkCode: '1200',
        isRecording: false,
        isAISpeaking: false,
        isProcessing: false,
        mediaRecorder: null,
        audioChunks: [],
        conversationHistory: [],
        atisStatus: 'pending',
        atisPollingTimer: null,
        npcAudioQueue: [],
        npcTimers: [],
        currentAudio: null,
        atisPlaying: false,
    };

    var dom = {};

    function cacheDom() {
        dom.pttButton = document.getElementById('ptt-button');
        dom.statusBar = document.getElementById('status-bar');
        dom.activeFrequency = document.getElementById('active-frequency');
        dom.standbyFrequency = document.getElementById('standby-frequency');
        dom.swapFrequency = document.getElementById('swap-frequency');
        dom.squawkInput = document.getElementById('squawk-input');
        dom.transcriptPanel = document.getElementById('transcript-panel');
        dom.transcriptToggle = document.getElementById('transcript-toggle');
        dom.transcriptLog = document.getElementById('transcript-log');
        dom.endSessionBtn = document.getElementById('end-session');
        dom.atisIndicator = document.getElementById('atis-indicator');
        dom.frequencyList = document.getElementById('frequency-list');
        dom.atisAudio = document.getElementById('atis-audio');
        dom.atisFreqItem = document.getElementById('atis-freq-item');
    }

    // -----------------------------------------------------------------------
    // Init
    // -----------------------------------------------------------------------

    document.addEventListener('DOMContentLoaded', function () {
        cacheDom();

        var params = new URLSearchParams(window.location.search);
        state.airport = params.get('airport') || '';
        state.scenario = params.get('scenario') || '';
        state.trafficDensity = parseInt(params.get('traffic_density') || '0', 10);
        state.callsign = params.get('callsign') || '';
        state.flightNumber = params.get('flight_number') || '';

        if (!state.apiKey) {
            state.apiKey = params.get('api_key') || '';
        }

        // sync initial dropdown values to state
        if (dom.activeFrequency) state.activeFrequency = dom.activeFrequency.value;
        if (dom.standbyFrequency) state.standbyFrequency = dom.standbyFrequency.value;

        highlightActiveFreq();
        setupEventListeners();
        startSession();
    });

    // -----------------------------------------------------------------------
    // Event Listeners
    // -----------------------------------------------------------------------

    function setupEventListeners() {
        // PTT
        if (dom.pttButton) {
            dom.pttButton.addEventListener('mousedown', handlePTTDown);
            dom.pttButton.addEventListener('mouseup', handlePTTUp);
            dom.pttButton.addEventListener('mouseleave', handlePTTUp);
            dom.pttButton.addEventListener('touchstart', function (e) { e.preventDefault(); handlePTTDown(); });
            dom.pttButton.addEventListener('touchend', function (e) { e.preventDefault(); handlePTTUp(); });
        }

        // Space bar PTT
        document.addEventListener('keydown', function (e) {
            if (e.code === 'Space' && !e.repeat && !isInputFocused(e)) { e.preventDefault(); handlePTTDown(); }
        });
        document.addEventListener('keyup', function (e) {
            if (e.code === 'Space' && !isInputFocused(e)) { e.preventDefault(); handlePTTUp(); }
        });

        // Active / Standby frequency
        if (dom.activeFrequency) {
            dom.activeFrequency.addEventListener('change', function () {
                state.activeFrequency = this.value;
                highlightActiveFreq();
                stopAtisStream();
            });
        }
        if (dom.standbyFrequency) {
            dom.standbyFrequency.addEventListener('change', function () {
                state.standbyFrequency = this.value;
            });
        }

        // Swap button
        if (dom.swapFrequency) {
            dom.swapFrequency.addEventListener('click', function () {
                var tmp = state.activeFrequency;
                state.activeFrequency = state.standbyFrequency;
                state.standbyFrequency = tmp;
                if (dom.activeFrequency) dom.activeFrequency.value = state.activeFrequency;
                if (dom.standbyFrequency) dom.standbyFrequency.value = state.standbyFrequency;
                highlightActiveFreq();
                stopAtisStream();
            });
        }

        // Frequency list click
        if (dom.frequencyList) {
            dom.frequencyList.addEventListener('click', function (e) {
                var item = e.target.closest('[data-frequency]');
                if (!item) return;
                var freq = item.dataset.frequency;

                if (freq === 'atis') {
                    toggleAtisStream();
                    return;
                }

                state.activeFrequency = freq;
                if (dom.activeFrequency) dom.activeFrequency.value = freq;
                highlightActiveFreq();
                stopAtisStream();
            });
        }

        // Squawk input
        if (dom.squawkInput) {
            dom.squawkInput.addEventListener('keypress', function (e) {
                var c = String.fromCharCode(e.which || e.keyCode);
                if (!/[0-7]/.test(c)) e.preventDefault();
            });
            dom.squawkInput.addEventListener('input', function () {
                var v = this.value.replace(/[^0-7]/g, '').slice(0, 4);
                this.value = v;
                state.squawkCode = v;
                this.style.borderColor = v.length === 0 ? '' : (/^[0-7]{4}$/.test(v) ? '#22c55e' : '#ef4444');
            });
        }

        // Transcript toggle
        if (dom.transcriptToggle) {
            dom.transcriptToggle.addEventListener('click', function () {
                if (!dom.transcriptPanel) return;
                var hidden = dom.transcriptPanel.style.display === 'none';
                dom.transcriptPanel.style.display = hidden ? 'block' : 'none';
                this.textContent = hidden ? 'Hide Transcript' : 'Show Transcript';
            });
        }

        // End session
        if (dom.endSessionBtn) {
            dom.endSessionBtn.addEventListener('click', handleEndSession);
        }
    }

    function isInputFocused(e) {
        var tag = e.target.tagName;
        return tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA';
    }

    // -----------------------------------------------------------------------
    // Frequency helpers
    // -----------------------------------------------------------------------

    function highlightActiveFreq() {
        var items = document.querySelectorAll('.freq-item[data-frequency]');
        items.forEach(function (fi) {
            fi.classList.toggle('active-freq', fi.dataset.frequency === state.activeFrequency);
        });
    }

    // -----------------------------------------------------------------------
    // ATIS live stream
    // -----------------------------------------------------------------------

    function toggleAtisStream() {
        if (state.atisPlaying) {
            stopAtisStream();
        } else {
            startAtisStream();
        }
    }

    function startAtisStream() {
        if (!dom.atisAudio) return;
        dom.atisAudio.play().catch(function (err) {
            updateStatus('Cannot play ATIS stream: ' + err.message, 'error');
        });
        state.atisPlaying = true;
        if (dom.atisFreqItem) dom.atisFreqItem.classList.add('active-freq');
        updateStatus('Listening to ATIS...', 'info');
    }

    function stopAtisStream() {
        if (!dom.atisAudio) return;
        if (!state.atisPlaying) return;
        dom.atisAudio.pause();
        dom.atisAudio.currentTime = 0;
        state.atisPlaying = false;
        if (dom.atisFreqItem) dom.atisFreqItem.classList.remove('active-freq');
    }

    // -----------------------------------------------------------------------
    // PTT
    // -----------------------------------------------------------------------

    function handlePTTDown() {
        console.log('PTT down check:', { isAISpeaking: state.isAISpeaking, isProcessing: state.isProcessing, isRecording: state.isRecording, pttDisabled: dom.pttButton && dom.pttButton.disabled });
        if (state.isAISpeaking || state.isProcessing || state.isRecording) return;
        stopAtisStream();
        startRecording();
    }

    function handlePTTUp() {
        if (state.isRecording) stopRecording();
    }

    // -----------------------------------------------------------------------
    // Session
    // -----------------------------------------------------------------------

    async function startSession() {
        updateStatus('Initializing session...', 'info');

        try {
            var response = await fetch('/api/start_session', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    api_key: state.apiKey,
                    airport: state.airport,
                    scenario: state.scenario,
                    traffic_density: state.trafficDensity,
                    callsign: state.callsign,
                    flight_number: state.flightNumber,
                }),
            });

            var data = await response.json();
            if (!response.ok) {
                updateStatus('Error: ' + (data.error || 'Failed to start session'), 'error');
                return;
            }

            state.sessionId = data.session_id;
            updateStatus('Recording ATIS... (you can start talking)', 'info');
            startAtisPolling();

            // For arrival: ATC initiates first contact
            if (state.scenario === 'arrival') {
                requestInitialContact();
            }

        } catch (err) {
            updateStatus('Connection error: ' + err.message, 'error');
        }
    }

    async function requestInitialContact() {
        updateStatus('ATC initiating contact...', 'info');
        setPTTEnabled(false);

        try {
            var response = await fetch('/api/initial_contact', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    session_id: state.sessionId,
                    api_key: state.apiKey,
                }),
            });

            var data = await response.json();
            if (!response.ok) {
                updateStatus('Error: ' + (data.error || 'Initial contact failed'), 'error');
                setPTTEnabled(true);
                return;
            }

            if (data.reply) {
                addTranscriptEntry('atc', data.reply, '119.7');
            }

            // Schedule NPC messages
            var npcMessages = data.npc_messages || [];
            scheduleNpcMessages(npcMessages);

            if (data.reply_audio_url) {
                playAudio(data.reply_audio_url);
            } else {
                setPTTEnabled(true);
                updateStatus('Ready - Hold PTT to transmit', 'success');
            }

        } catch (err) {
            updateStatus('Connection error: ' + err.message, 'error');
            setPTTEnabled(true);
        }
    }

    // -----------------------------------------------------------------------
    // ATIS Polling
    // -----------------------------------------------------------------------

    function startAtisPolling() {
        pollAtisStatus();
        state.atisPollingTimer = setInterval(pollAtisStatus, 5000);
    }

    async function pollAtisStatus() {
        if (!state.sessionId) return;
        try {
            var response = await fetch('/api/atis_status/' + state.sessionId);
            var data = await response.json();

            if (!response.ok) {
                if (response.status === 404) {
                    updateStatus('Session lost. Please restart.', 'error');
                    stopAtisPolling();
                }
                return;
            }

            if (data.status === 'ready') {
                state.atisStatus = 'ready';
                stopAtisPolling();
                if (dom.atisIndicator) {
                    dom.atisIndicator.textContent = 'Ready';
                    dom.atisIndicator.classList.add('atis-ready');
                }
                updateStatus('Ready - Hold PTT to transmit (Space bar)', 'success');
            } else {
                state.atisStatus = 'recording';
                if (dom.atisIndicator) {
                    dom.atisIndicator.textContent = 'Recording...';
                }
            }
        } catch (err) { /* ignore polling errors */ }
    }

    function stopAtisPolling() {
        if (state.atisPollingTimer) {
            clearInterval(state.atisPollingTimer);
            state.atisPollingTimer = null;
        }
    }

    // -----------------------------------------------------------------------
    // Recording
    // -----------------------------------------------------------------------

    async function startRecording() {
        if (state.isAISpeaking || state.isProcessing) return;

        try {
            var stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            var mimeType = 'audio/webm;codecs=opus';
            if (!MediaRecorder.isTypeSupported(mimeType)) {
                mimeType = 'audio/webm';
                if (!MediaRecorder.isTypeSupported(mimeType)) mimeType = '';
            }

            var options = mimeType ? { mimeType: mimeType } : {};
            state.mediaRecorder = new MediaRecorder(stream, options);
            state.audioChunks = [];

            state.mediaRecorder.ondataavailable = function (e) {
                if (e.data.size > 0) state.audioChunks.push(e.data);
            };

            state.mediaRecorder.onstop = function () {
                stream.getTracks().forEach(function (t) { t.stop(); });
                if (state.audioChunks.length === 0) return;
                var blob = new Blob(state.audioChunks, { type: mimeType || 'audio/webm' });
                sendMessage(blob);
            };

            state.mediaRecorder.start();
            state.isRecording = true;
            if (dom.pttButton) dom.pttButton.classList.add('recording');
            updateStatus('Transmitting...', 'warning');

        } catch (err) {
            updateStatus('Microphone access denied: ' + err.message, 'error');
        }
    }

    function stopRecording() {
        if (!state.isRecording || !state.mediaRecorder) return;
        state.isRecording = false;
        if (dom.pttButton) dom.pttButton.classList.remove('recording');

        try {
            if (state.mediaRecorder.state !== 'inactive') state.mediaRecorder.stop();
        } catch (err) { /* already stopped */ }

        updateStatus('Processing...', 'info');
    }

    // -----------------------------------------------------------------------
    // Send Message
    // -----------------------------------------------------------------------

    async function sendMessage(audioBlob) {
        state.isProcessing = true;
        setPTTEnabled(false);
        updateStatus('Processing...', 'info');

        try {
            var formData = new FormData();
            formData.append('audio', audioBlob, 'recording.webm');
            formData.append('session_id', state.sessionId);
            formData.append('api_key', state.apiKey);
            formData.append('active_frequency', state.activeFrequency);
            formData.append('squawk_code', state.squawkCode);

            var response = await fetch('/api/send_message', { method: 'POST', body: formData });
            var data = await response.json();

            if (!response.ok) {
                updateStatus('Error: ' + (data.error || 'Message failed'), 'error');
                state.isProcessing = false;
                setPTTEnabled(true);
                return;
            }

            // User transcript
            if (data.user_transcript) {
                addTranscriptEntry('pilot', data.user_transcript, state.activeFrequency);
            }

            // ATC reply
            if (data.reply) {
                addTranscriptEntry('atc', data.reply, state.activeFrequency);
            }

            // Frequency warning
            if (data.is_frequency_correct === false) {
                updateStatus('Wrong frequency! Check your active frequency.', 'warning');
            }

            // Schedule NPC messages at random delays (3-15s after ATC finishes)
            var npcMessages = data.npc_messages || [];
            scheduleNpcMessages(npcMessages);

            if (data.reply_audio_url) {
                playAudio(data.reply_audio_url);
            } else {
                state.isProcessing = false;
                setPTTEnabled(true);
                updateStatus('Ready - Hold PTT to transmit', 'success');
            }

        } catch (err) {
            updateStatus('Connection error: ' + err.message, 'error');
            state.isProcessing = false;
            setPTTEnabled(true);
        }
    }

    // -----------------------------------------------------------------------
    // Audio Playback
    // -----------------------------------------------------------------------

    function playAudio(url) {
        console.log('playAudio:', url);
        state.isAISpeaking = true;
        state.isProcessing = false;
        setPTTEnabled(false);
        updateStatus('ATC Speaking...', 'info');

        var audio = new Audio(url);
        state.currentAudio = audio;

        audio.addEventListener('ended', function () {
            console.log('audio ended');
            state.currentAudio = null;
            finishAudioPlayback();
        });

        audio.addEventListener('error', function (e) {
            console.error('audio error', e);
            state.currentAudio = null;
            finishAudioPlayback();
        });

        audio.play().then(function () {
            console.log('audio playing, duration:', audio.duration);
        }).catch(function (err) {
            console.error('audio play failed', err);
            state.currentAudio = null;
            finishAudioPlayback();
        });
    }

    // -----------------------------------------------------------------------
    // NPC Random Scheduling
    // -----------------------------------------------------------------------

    function scheduleNpcMessages(npcMessages) {
        if (!npcMessages || npcMessages.length === 0) return;

        for (var i = 0; i < npcMessages.length; i++) {
            (function (npc, index) {
                var delay = (3 + Math.random() * 12) * 1000; // 3-15 seconds
                var timerId = setTimeout(function () {
                    playNpcAudio(npc);
                }, delay);
                state.npcTimers.push(timerId);
            })(npcMessages[i], i);
        }
    }

    function playNpcAudio(npc, skipTranscript) {
        var callsign = npc.callsign || 'TRAFFIC';
        var message = npc.message || '';
        var audioUrl = npc.audio_url;

        // If ATC or another NPC is currently speaking, queue it to play after
        if (state.isAISpeaking || state.isProcessing || state.currentAudio) {
            state.npcAudioQueue.push({ npc: npc });
            return;
        }

        // Add transcript entry when NPC actually speaks
        if (!skipTranscript) {
            addTranscriptEntry('npc', callsign + ': ' + message, state.activeFrequency);
        }

        if (!audioUrl) {
            // No audio - continue draining the queue
            if (state.npcAudioQueue.length > 0) {
                var next = state.npcAudioQueue.shift();
                playNpcAudio(next.npc);
            } else {
                state.isAISpeaking = false;
                state.isProcessing = false;
                setPTTEnabled(true);
                updateStatus('Ready - Hold PTT to transmit', 'success');
            }
            return;
        }

        state.isAISpeaking = true;
        setPTTEnabled(false);
        updateStatus('Traffic on frequency...', 'info');

        var audio = new Audio(audioUrl);
        state.currentAudio = audio;

        audio.addEventListener('ended', function () {
            state.currentAudio = null;
            finishAudioPlayback();
        });

        audio.addEventListener('error', function () {
            state.currentAudio = null;
            finishAudioPlayback();
        });

        audio.play().catch(function () {
            state.currentAudio = null;
            finishAudioPlayback();
        });
    }

    function finishAudioPlayback() {
        console.log('finishAudioPlayback called, npcQueue:', state.npcAudioQueue.length);
        // Reset state BEFORE draining queue so playNpcAudio doesn't re-queue
        state.isAISpeaking = false;
        state.isProcessing = false;
        state.currentAudio = null;

        if (state.npcAudioQueue.length > 0) {
            var next = state.npcAudioQueue.shift();
            playNpcAudio(next.npc);
            return;
        }
        setPTTEnabled(true);
        updateStatus('Ready - Hold PTT to transmit', 'success');
    }

    function clearNpcTimers() {
        for (var i = 0; i < state.npcTimers.length; i++) {
            clearTimeout(state.npcTimers[i]);
        }
        state.npcTimers = [];
        state.npcAudioQueue = [];
    }

    // -----------------------------------------------------------------------
    // End Session
    // -----------------------------------------------------------------------

    async function handleEndSession() {
        if (!state.sessionId) return;
        if (!confirm('End practice session?')) return;

        updateStatus('Generating score...', 'info');
        setPTTEnabled(false);
        stopAtisStream();

        if (state.currentAudio) { state.currentAudio.pause(); state.currentAudio = null; state.isAISpeaking = false; }
        clearNpcTimers();
        stopAtisPolling();

        try {
            var response = await fetch('/api/end_session', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ session_id: state.sessionId, api_key: state.apiKey }),
            });

            var data = await response.json();
            if (!response.ok) {
                updateStatus('Error: ' + (data.error || 'Failed'), 'error');
                return;
            }
            showScoringOverlay(data);

        } catch (err) {
            updateStatus('Connection error: ' + err.message, 'error');
        }
    }

    // -----------------------------------------------------------------------
    // Scoring Overlay
    // -----------------------------------------------------------------------

    function showScoringOverlay(scoring) {
        var overlay = document.createElement('div');
        overlay.className = 'scoring-overlay';

        var totalScore = scoring.total_score != null ? scoring.total_score : '--';
        var categories = scoring.categories || {};
        var suggestions = scoring.suggestions || [];

        // Categories can be a dict {name: score}
        var catHtml = '';
        var catKeys = Object.keys(categories);
        for (var i = 0; i < catKeys.length; i++) {
            var name = catKeys[i].replace(/_/g, ' ');
            var score = categories[catKeys[i]];
            var pct = Math.min(100, Math.max(0, score));

            catHtml += '<div class="scoring-category">';
            catHtml += '<div class="scoring-category-header"><span>' + esc(name) + '</span><span>' + score + '/100</span></div>';
            catHtml += '<div class="scoring-progress-bar"><div class="scoring-progress-fill" style="width:' + pct + '%"></div></div>';
            catHtml += '</div>';
        }

        var sugHtml = '';
        if (suggestions.length > 0) {
            sugHtml = '<ul class="scoring-suggestions">';
            for (var j = 0; j < suggestions.length; j++) sugHtml += '<li>' + esc(suggestions[j]) + '</li>';
            sugHtml += '</ul>';
        }

        overlay.innerHTML =
            '<div class="scoring-modal">' +
            '<h2>Session Results</h2>' +
            '<div class="scoring-total"><span class="scoring-total-label">Total Score</span><span class="scoring-total-value">' + esc(String(totalScore)) + '</span></div>' +
            '<div class="scoring-categories">' + catHtml + '</div>' +
            (sugHtml ? '<h3>Suggestions</h3>' + sugHtml : '') +
            '<button class="scoring-back-btn" id="scoring-back-btn">Back to Home</button>' +
            '</div>';

        document.body.appendChild(overlay);
        document.getElementById('scoring-back-btn').addEventListener('click', function () { window.location.href = '/'; });
    }

    // -----------------------------------------------------------------------
    // Transcript
    // -----------------------------------------------------------------------

    function addTranscriptEntry(role, text, frequency) {
        if (!dom.transcriptLog) return;

        var entry = document.createElement('div');
        entry.className = 'transcript-entry transcript-' + role;

        var label = role === 'pilot' ? (state.callsign || 'PILOT') : role === 'atc' ? 'ATC' : 'TRAFFIC';
        var freqStr = frequency ? frequency + ' MHz' : '';

        entry.innerHTML =
            '<span class="transcript-prefix">' + (freqStr ? '[' + freqStr + '] ' : '') + esc(label) + ': </span>' +
            '<span class="transcript-text">' + esc(text) + '</span>';

        dom.transcriptLog.appendChild(entry);
        dom.transcriptLog.scrollTop = dom.transcriptLog.scrollHeight;
    }

    // -----------------------------------------------------------------------
    // UI Helpers
    // -----------------------------------------------------------------------

    function updateStatus(text, type) {
        if (!dom.statusBar) return;
        dom.statusBar.textContent = text;
        dom.statusBar.className = 'status-bar' + (type ? ' status-' + type : '');
    }

    function setPTTEnabled(enabled) {
        if (!dom.pttButton) return;
        dom.pttButton.disabled = !enabled;
        dom.pttButton.classList.toggle('disabled', !enabled);
    }

    function esc(t) {
        var d = document.createElement('div');
        d.appendChild(document.createTextNode(t));
        return d.innerHTML;
    }

})();
