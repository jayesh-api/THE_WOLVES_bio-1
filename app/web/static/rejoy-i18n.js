(function () {
  const LANG_LOCALE = {
    en: 'en-IN',
    hi: 'hi-IN',
    mr: 'mr-IN'
  };

  const I18N = {
    en: {
      brand_tag: 'Patient View',
      nav_plan: 'Plan',
      nav_log: 'Log',
      nav_updates: 'Updates',
      nav_meds: 'Medications',
      nav_shop: 'Shop',
      nav_settings: 'Settings',
      alerts: 'Alerts',
      settings: 'Settings',
      switch_user: 'Switch user',
      desktop: 'Desktop',
      phone: 'Phone',
      simulated: 'Simulated',
      good_morning: 'Good morning',
      good_afternoon: 'Good afternoon',
      good_evening: 'Good evening',
      appt_in: 'Appointment in',
      days: 'days',
      sessions_confirmed: 'sessions confirmed complete',
      completion_disclaimer: 'Completion shows adherence, not recovery. Your clinician reviews your progress.',
      this_week: 'This week',
      read_aloud: 'Listen',
      stop_audio: 'Stop audio',
      speak_note: 'Voice input',
      listening: 'Listening… tap to stop',
      voice_unsupported: 'Voice input is not supported in this browser. Try Chrome or Edge.',
      voice_error: 'Could not capture audio. Check mic permission and try again.',
      status_completed: 'Completed',
      status_partial: 'Partial',
      status_unknown: 'Awaiting clarification',
      status_not_done: 'Confirmed not done',
      status_due_today: 'Due today',
      status_upcoming: 'Upcoming',
      notif_title: 'Session & Care Alerts',
      notif_empty: 'All caught up! No missed session or medication alerts.',
      notif_browser_btn: 'Browser alerts',
      notif_browser_on: 'Browser alerts active',
      notif_dismiss: 'Dismiss',
      notif_log_now: 'Log now',
      notif_open_meds: 'Open Meds',
      notif_banner_title: 'Attention needed',
      lang_label: 'Language',
      lang_desc: 'Switch labels and voice recognition between English, Hindi, and Marathi.',
      log_tab_heading: 'Log a session',
      notes_label: 'How did it go? (optional note)',
      notes_placeholder: 'Write or tap microphone to speak in English, Hindi, or Marathi…',
      save_btn: 'Save session',
      meds_title: 'Medication Reminder',
      meds_subtitle: 'Track which medicines you took today and which ones you missed.',
      meds_disclaimer: 'Log only. Always follow your prescribing clinician’s dosage instructions.',
      meds_taken: 'Taken',
      meds_missed: 'Did not take',
      meds_pending: 'Pending',
      meds_all: 'All',
      meds_took_btn: 'I took it',
      meds_missed_btn: "Didn't take it",
      meds_add_btn: 'Add medication',
      meds_history: 'Log history (Taken vs Not Taken)',
      meds_adherence: 'Today’s checklist',
      meds_speak: 'Read schedule',
      slot_morning: 'Morning',
      slot_afternoon: 'Afternoon',
      slot_evening: 'Evening',
      shop_title: 'Rehab Gear & Trackers',
      shop_subtitle: 'Fitbit wearables, strength bands, mats, and recovery tools for your home routine.',
      shop_search: 'Search Fitbit, bands, dumbbells…',
      shop_all: 'All',
      shop_wearables: 'Wearables',
      shop_strength: 'Strength',
      shop_mobility: 'Mobility',
      shop_recovery: 'Recovery',
      shop_support: 'Support',
      shop_add_bag: 'Add to bag',
      shop_bag: 'Bag',
      shop_checkout: 'Place demo order',
      shop_empty_bag: 'Your bag is empty. Add items like Fitbit or bands to try checkout.'
    },
    hi: {
      brand_tag: 'रोगी दृश्य',
      nav_plan: 'योजना',
      nav_log: 'लॉग',
      nav_updates: 'अपडेट्स',
      nav_meds: 'दवाइयाँ',
      nav_shop: 'शॉप',
      nav_settings: 'सेटिंग्स',
      alerts: 'अलर्ट',
      settings: 'सेटिंग्स',
      switch_user: 'उपयोगकर्ता बदलें',
      desktop: 'डेस्कटॉप',
      phone: 'फ़ोन',
      simulated: 'सिमुलेटेड',
      good_morning: 'सुप्रभात',
      good_afternoon: 'नमस्कार',
      good_evening: 'शुभ संध्या',
      appt_in: 'अपॉइंटमेंट में',
      days: 'दिन',
      sessions_confirmed: 'सत्र पूर्ण दर्ज किए गए',
      completion_disclaimer: 'यह केवल नियमितता दिखाता है, रिकवरी नहीं। आपके डॉक्टर आपकी प्रगति की समीक्षा करते हैं।',
      this_week: 'इस सप्ताह',
      read_aloud: 'सुनें',
      stop_audio: 'रोकें',
      speak_note: 'बोलकर लिखें',
      listening: 'सुन रहा हूँ… रोकने के लिए दबाएँ',
      voice_unsupported: 'इस ब्राउज़र में वॉइस इनपुट समर्थित नहीं है। Chrome या Edge आज़माएँ।',
      voice_error: 'आवाज़ रिकॉर्ड नहीं हो सकी। माइक्रोफ़ोन अनुमति जांचें।',
      status_completed: 'पूर्ण',
      status_partial: 'आंशिक',
      status_unknown: 'स्पष्टीकरण प्रतीक्षित',
      status_not_done: 'नहीं किया गया',
      status_due_today: 'आज बाकी',
      status_upcoming: 'आगामी',
      notif_title: 'सत्र और देखभाल अलर्ट',
      notif_empty: 'सब अपडेट है! कोई छूटा हुआ सत्र या दवा अलर्ट नहीं है।',
      notif_browser_btn: 'ब्राउज़र अलर्ट',
      notif_browser_on: 'ब्राउज़र अलर्ट चालू',
      notif_dismiss: 'हटाएँ',
      notif_log_now: 'अभी लॉग करें',
      notif_open_meds: 'दवाइयाँ खोलें',
      notif_banner_title: 'ध्यान दें',
      lang_label: 'भाषा (Language)',
      lang_desc: 'ऐप लेबल और वॉइस इनपुट को अंग्रेज़ी, हिंदी या मराठी में चुनें।',
      log_tab_heading: 'सत्र लॉग करें',
      notes_label: 'सत्र कैसा रहा? (वैकल्पिक नोट)',
      notes_placeholder: 'लिखें या हिंदी/मराठी/अंग्रेज़ी में बोलने के लिए माइक दबाएँ…',
      save_btn: 'सत्र सहेजें',
      meds_title: 'दवा रिमाइंडर',
      meds_subtitle: 'देखें कि आज आपने कौन-सी दवा ली और कौन-सी छूट गई।',
      meds_disclaimer: 'केवल लॉग रखने के लिए। हमेशा अपने डॉक्टर के बताए अनुसार खुराक लें।',
      meds_taken: 'ली गई',
      meds_missed: 'नहीं ली गई',
      meds_pending: 'बाकी',
      meds_all: 'सभी',
      meds_took_btn: 'मैंने ले ली',
      meds_missed_btn: 'नहीं ली',
      meds_add_btn: 'दवा जोड़ें',
      meds_history: 'लॉग इतिहास (ली गई बनाम नहीं ली गई)',
      meds_adherence: 'आज की दवा सूची',
      meds_speak: 'सूची सुनें',
      slot_morning: 'सुबह',
      slot_afternoon: 'दोपहर',
      slot_evening: 'शाम',
      shop_title: 'रिहैब गियर और ट्रैकर शॉप',
      shop_subtitle: 'घर पर व्यायाम के लिए Fitbit, रेज़िस्टेंस बैंड, मैट और रिकवरी उत्पाद।',
      shop_search: 'Fitbit, बैंड, डंबेल खोजें…',
      shop_all: 'सभी',
      shop_wearables: 'वियरेबल्स',
      shop_strength: 'स्ट्रेंथ',
      shop_mobility: 'मोबिलिटी',
      shop_recovery: 'रिकवरी',
      shop_support: 'सपोर्ट',
      shop_add_bag: 'बैग में जोड़ें',
      shop_bag: 'बैग',
      shop_checkout: 'डेमो ऑर्डर करें',
      shop_empty_bag: 'आपका बैग खाली है। डेमो ऑर्डर के लिए Fitbit या बैंड जोड़ें।'
    },
    mr: {
      brand_tag: 'रुग्ण दृश्य',
      nav_plan: 'नियोजन',
      nav_log: 'नोंद',
      nav_updates: 'अपडेट्स',
      nav_meds: 'औषधे',
      nav_shop: 'शॉप',
      nav_settings: 'सेटिंग्ज',
      alerts: 'सूचना',
      settings: 'सेटिंग्ज',
      switch_user: 'वापरकर्ता बदला',
      desktop: 'डेस्कटॉप',
      phone: 'फोन',
      simulated: 'सिम्युलेटेड',
      good_morning: 'सुप्रभात',
      good_afternoon: 'नमस्कार',
      good_evening: 'शुभ संध्याकाळ',
      appt_in: 'अपॉइंटमेंटला',
      days: 'दिवस',
      sessions_confirmed: 'सत्रे पूर्ण नोंदवली',
      completion_disclaimer: 'हे फक्त नियमितता दाखवते, बरे होणे नाही. तुमचे डॉक्टर प्रगती तपासतात.',
      this_week: 'हा आठवडा',
      read_aloud: 'ऐका',
      stop_audio: 'थांबवा',
      speak_note: 'बोलून नोंदवा',
      listening: 'ऐकत आहे… थांबवण्यासाठी दाबा',
      voice_unsupported: 'या ब्राउझरमध्ये व्हॉइस इनपुट उपलब्ध नाही. Chrome किंवा Edge वापरा.',
      voice_error: 'आवाज रेकॉर्ड होऊ शकला नाही. मायक्रोफोन परवानगी तपासा.',
      status_completed: 'पूर्ण',
      status_partial: 'अर्धवट',
      status_unknown: 'स्पष्टीकरण प्रलंबित',
      status_not_done: 'केले नाही',
      status_due_today: 'आज बाकी',
      status_upcoming: 'आगामी',
      notif_title: 'सत्र व काळजी सूचना',
      notif_empty: 'सर्व अद्ययावत आहे! कोणतेही चुकलेले सत्र किंवा औषध सूचना नाही.',
      notif_browser_btn: 'ब्राउझर सूचना',
      notif_browser_on: 'ब्राउझर सूचना सुरू',
      notif_dismiss: 'काढा',
      notif_log_now: 'आता नोंदवा',
      notif_open_meds: 'औषधे उघडा',
      notif_banner_title: 'लक्ष द्या',
      lang_label: 'भाषा (Language)',
      lang_desc: 'लेबल्स आणि व्हॉइस इनपुटसाठी इंग्रजी, हिंदी किंवा मराठी निवडा.',
      log_tab_heading: 'सत्र नोंदवा',
      notes_label: 'सत्र कसे झाले? (पर्यायी टीप)',
      notes_placeholder: 'लिहा किंवा मराठी/हिंदी/इंग्रजीत बोलण्यासाठी माइक दाबा…',
      save_btn: 'सत्र जतन करा',
      meds_title: 'औषध रिमाइंडर',
      meds_subtitle: 'आज कोणती औषधे घेतली आणि कोणती राहिली ते पहा.',
      meds_disclaimer: 'फक्त नोंदीसाठी. नेहमी तुमच्या डॉक्टरांच्या सल्ल्यानुसार डोस घ्या.',
      meds_taken: 'घेतले',
      meds_missed: 'घेतले नाही',
      meds_pending: 'बाकी',
      meds_all: 'सर्व',
      meds_took_btn: 'मी घेतले',
      meds_missed_btn: 'घेतले नाही',
      meds_add_btn: 'औषध जोडा',
      meds_history: 'नोंद इतिहास (घेतले आणि चुकलेले)',
      meds_adherence: 'आजची औषधे',
      meds_speak: 'वेळापत्रक ऐका',
      slot_morning: 'सकाळ',
      slot_afternoon: 'दुपार',
      slot_evening: 'संध्याकाळ',
      shop_title: 'रिहॅब साधने व ट्रॅकर शॉप',
      shop_subtitle: 'घरच्या व्यायामासाठी Fitbit, बँड्स, मॅट आणि रिकव्हरी साहित्य.',
      shop_search: 'Fitbit, बँड, डंबेल शोधा…',
      shop_all: 'सर्व',
      shop_wearables: 'वेअरेबल्स',
      shop_strength: 'स्ट्रेंथ',
      shop_mobility: 'मोबिलिटी',
      shop_recovery: 'रिकव्हरी',
      shop_support: 'सपोर्ट',
      shop_add_bag: 'बॅगेत जोडा',
      shop_bag: 'बॅग',
      shop_checkout: 'डेमो ऑर्डर करा',
      shop_empty_bag: 'तुमची बॅग रिकामी आहे. डेमो ऑर्डरसाठी Fitbit किंवा बँड निवडा.'
    }
  };

  window.REJOY_I18N = I18N;
  window.rejoyT = function (lang, key, fallback) {
    const dict = I18N[lang] || I18N.en;
    return dict[key] || I18N.en[key] || fallback || key;
  };

  window.rejoyGetSavedLang = function (serverLang) {
    const valid = ['en', 'hi', 'mr'];
    if (valid.includes(serverLang) && serverLang !== 'en') return serverLang;
    try {
      const local = localStorage.getItem('rejoy_lang');
      if (valid.includes(local) && !serverLang) return local;
    } catch (e) {}
    return valid.includes(serverLang) ? serverLang : 'en';
  };

  window.RejoyVoice = {
    isTtsSupported() {
      return typeof window !== 'undefined' && 'speechSynthesis' in window;
    },
    isSttSupported() {
      return typeof window !== 'undefined' && (
        ('mediaDevices' in navigator && 'getUserMedia' in navigator.mediaDevices && 'MediaRecorder' in window) ||
        'SpeechRecognition' in window ||
        'webkitSpeechRecognition' in window
      );
    },
    hasMediaRecorder() {
      return typeof window !== 'undefined' &&
        typeof navigator !== 'undefined' &&
        !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
    },
    describeMicError(errCode, lang) {
      const code = String(errCode || '').toLowerCase();
      const map = {
        en: {
          denied: 'Microphone permission was blocked in this browser tab. Allow mic access in the address bar (or open http://127.0.0.1:8000 in Chrome/Edge) or type below.',
          no_device: 'No microphone was detected on this device. Connect a mic or type your question below.',
          no_speech: 'No speech was heard. Tap the mic and speak a little closer.',
          unsupported: 'Voice recording is unavailable in this browser tab. Open http://127.0.0.1:8000 in Chrome/Edge or type below.'
        },
        hi: {
          denied: 'इस ब्राउज़र टैब में माइक्रोफ़ोन की अनुमति बंद है। एड्रेस बार से माइक की अनुमति दें (या Chrome/Edge में खोलें) या नीचे टाइप करें।',
          no_device: 'इस डिवाइस पर कोई माइक्रोफ़ोन नहीं मिला। माइक जोड़ें या नीचे टाइप करें।',
          no_speech: 'कोई आवाज़ सुनाई नहीं दी। माइक दबाकर थोड़ा पास से बोलें।',
          unsupported: 'इस ब्राउज़र टैब में वॉइस रिकॉर्डिंग उपलब्ध नहीं है। Chrome/Edge में खोलें या नीचे टाइप करें।'
        },
        mr: {
          denied: 'या ब्राउझर टॅबमध्ये मायक्रोफोन परवानगी नाकारली आहे. अ‍ॅड्रेस बारमधून माइकला परवानगी द्या (किंवा Chrome/Edge मध्ये उघडा) किंवा खाली टाइप करा.',
          no_device: 'या डिव्हाइसवर मायक्रोफोन सापडला नाही. माइक जोडा किंवा खाली टाइप करा.',
          no_speech: 'आवाज ऐकू आला नाही. माइक दाबून जवळून बोला.',
          unsupported: 'या ब्राउझर टॅबमध्ये व्हॉइस रेकॉर्डिंग उपलब्ध नाही. Chrome/Edge वापरा किंवा खाली टाइप करा.'
        }
      };
      const d = map[lang] || map.en;
      if (code.includes('notallowed') || code.includes('not-allowed') || code.includes('permission')) return d.denied;
      if (code.includes('notfound') || code.includes('no-device') || code.includes('audio-capture')) return d.no_device;
      if (code.includes('no-speech') || code.includes('empty')) return d.no_speech;
      if (code.includes('unsupported') || code.includes('service-not-allowed')) return d.unsupported;
      return d.denied;
    },
    startAudioRecording({ lang, onRecorded, onError, onStop, onLevel, autoStopSilence }) {
      if (!this.hasMediaRecorder()) {
        if (onError) onError('unsupported');
        return null;
      }
      let activeStream = null;
      let recorder = null;
      let stoppedEarly = false;
      let rafId = null;
      let audioCtx = null;
      let speechRec = null;
      let capturedTranscript = '';
      const chunks = [];

      const stopMeter = () => {
        if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
        if (audioCtx) { try { audioCtx.close(); } catch (e) {} audioCtx = null; }
        if (speechRec) { try { speechRec.stop(); } catch (e) {} speechRec = null; }
      };

      const finishNow = () => {
        stoppedEarly = true;
        try {
          if (recorder && recorder.state !== 'inactive') {
            recorder.stop();
          } else {
            stopMeter();
            if (activeStream) activeStream.getTracks().forEach(t => t.stop());
            if (onStop) onStop();
          }
        } catch (e) {
          stopMeter();
          if (onStop) onStop();
        }
      };

      navigator.mediaDevices.getUserMedia({ audio: true })
        .then((stream) => {
          if (stoppedEarly) {
            stream.getTracks().forEach(t => t.stop());
            return;
          }
          activeStream = stream;

          // Parallel browser SpeechRecognition (if available) as instant fallback transcript
          const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
          if (Rec) {
            try {
              speechRec = new Rec();
              speechRec.lang = LANG_LOCALE[lang] || 'en-IN';
              speechRec.interimResults = false;
              speechRec.continuous = true;
              speechRec.onresult = (ev) => {
                const txt = Array.from(ev.results || []).map(r => (r[0] ? r[0].transcript : '')).join(' ').trim();
                if (txt) capturedTranscript = txt;
              };
              speechRec.onerror = () => {};
              speechRec.start();
            } catch (e) {}
          }

          // Live Siri-style waveform analyser + smart silence auto-stop
          const AudioContextCls = window.AudioContext || window.webkitAudioContext;
          if (AudioContextCls && (onLevel || autoStopSilence)) {
            try {
              audioCtx = new AudioContextCls();
              const src = audioCtx.createMediaStreamSource(stream);
              const analyser = audioCtx.createAnalyser();
              analyser.fftSize = 64;
              src.connect(analyser);
              const dataArr = new Uint8Array(analyser.frequencyBinCount);
              let heardSpeech = false;
              let lastSpeechTs = performance.now();
              const startTs = lastSpeechTs;

              const tick = () => {
                if (stoppedEarly || !analyser) return;
                analyser.getByteFrequencyData(dataArr);
                const bins = [1, 3, 5, 7, 9, 11, 13, 15, 17].map(i => dataArr[i] || 0);
                const avg = bins.reduce((a, b) => a + b, 0) / bins.length;
                if (onLevel) {
                  onLevel(bins.map(v => Math.max(10, Math.min(48, Math.round(10 + (v / 255) * 38)))));
                }
                const now = performance.now();
                if (avg > 18) {
                  heardSpeech = true;
                  lastSpeechTs = now;
                } else if (autoStopSilence) {
                  if (heardSpeech && (now - lastSpeechTs) > 1350) {
                    finishNow();
                    return;
                  }
                  if (!heardSpeech && (now - startTs) > 6500) {
                    finishNow();
                    return;
                  }
                }
                rafId = requestAnimationFrame(tick);
              };
              rafId = requestAnimationFrame(tick);
            } catch (e) {}
          }

          const preferred = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4'];
          const mimeType = preferred.find(m => MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(m)) || '';
          recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
          recorder.ondataavailable = (ev) => {
            if (ev.data && ev.data.size > 0) chunks.push(ev.data);
          };
          recorder.onstop = () => {
            stopMeter();
            stream.getTracks().forEach(t => t.stop());
            const finalMime = (recorder && recorder.mimeType) || mimeType || 'audio/webm';
            const blob = new Blob(chunks, { type: finalMime });
            if (onStop) onStop();
            if (blob.size < 400 && !capturedTranscript) {
              if (onError) onError('no-speech');
            } else if (onRecorded) {
              onRecorded(blob, finalMime, capturedTranscript);
            }
          };
          recorder.start(250);
        })
        .catch((err) => {
          stopMeter();
          const name = (err && (err.name || err.message)) || 'not-allowed';
          if (onError) onError(name);
        });

      return {
        mode: 'media',
        stop: finishNow
      };
    },
    speak(text, lang, onState) {
      if (!this.isTtsSupported() || !text) return false;
      try {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(text);
        const locale = LANG_LOCALE[lang] || 'en-IN';
        utter.lang = locale;
        utter.rate = 0.96;
        const voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
        const match = voices.find(v => v.lang === locale) || voices.find(v => v.lang && v.lang.startsWith(locale.slice(0, 2)));
        if (match) utter.voice = match;
        utter.onend = () => { if (onState) onState(false); };
        utter.onerror = () => { if (onState) onState(false); };
        if (onState) onState(true);
        window.speechSynthesis.speak(utter);
        return true;
      } catch (e) {
        if (onState) onState(false);
        return false;
      }
    },
    stopSpeaking() {
      try {
        if (this.isTtsSupported()) window.speechSynthesis.cancel();
      } catch (e) {}
    },
    listen({ lang, onResult, onAudioBlob, onError, onEnd, onLevel, autoStopSilence }) {
      const hasMedia = this.hasMediaRecorder();
      if (hasMedia && typeof onAudioBlob === 'function') {
        return this.startAudioRecording({
          lang,
          onRecorded: (blob, mime, fallbackTxt) => onAudioBlob(blob, mime, fallbackTxt),
          onError: (code) => {
            if (onError) onError(code);
          },
          onStop: () => {
            if (onEnd) onEnd();
          },
          onLevel,
          autoStopSilence: !!autoStopSilence
        });
      }

      const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!Rec) {
        if (onError) onError('unsupported');
        return null;
      }
      const rec = new Rec();
      rec.lang = LANG_LOCALE[lang] || 'en-IN';
      rec.interimResults = false;
      rec.continuous = false;
      rec.maxAlternatives = 1;
      rec.onresult = (event) => {
        const transcript = Array.from(event.results || [])
          .map(r => (r[0] ? r[0].transcript : ''))
          .join(' ')
          .trim();
        if (transcript && onResult) onResult(transcript);
      };
      rec.onerror = (ev) => {
        if (onError) onError(ev && ev.error ? ev.error : 'error');
      };
      rec.onend = () => {
        if (onEnd) onEnd();
      };
      try {
        rec.start();
        return rec;
      } catch (e) {
        if (onError) onError('error');
        return null;
      }
    },
    async triggerBrowserNotification(title, body) {
      if (typeof window === 'undefined' || !('Notification' in window)) return false;
      if (Notification.permission === 'granted') {
        try {
          new Notification(title, { body });
          return true;
        } catch (e) {
          return false;
        }
      }
      return false;
    }
  };

  window.rejoyShellMixin = function (initial, onRefresh) {
    const simNow = initial.sim_now || (initial.medications && initial.medications.sim_now) || '2026-12-23T10:30:00+05:30';
    return {
      notifs: initial.notifications || { unread_count: 0, counts: { session_alerts: 0, medication_alerts: 0 }, notifications: [] },
      layoutPreference: (initial.preferences && initial.preferences.layout) || 'auto',
      language: window.rejoyGetSavedLang(initial.preferences && initial.preferences.language),
      langChoices: [
        { code: 'en', short: 'EN', label: 'English' },
        { code: 'hi', short: 'हिं', label: 'हिन्दी (Hindi)' },
        { code: 'mr', short: 'म', label: 'मराठी (Marathi)' }
      ],
      layoutOptions: [
        { value: 'desktop', label: 'Desktop version', desc: 'Full desktop view on wide screens', icon: 'monitor', tint: 'bg-leaf-soft text-leaf-ink' },
        { value: 'phone', label: 'Phone version', desc: 'Compact 430px phone frame preview', icon: 'smartphone', tint: 'bg-sky-soft text-sky-ink' },
        { value: 'auto', label: 'Auto (fit screen)', desc: 'Desktop on wide screens, Phone on small screens', icon: 'settings', tint: 'bg-sun-soft text-sun-ink' }
      ],
      windowWidth: window.innerWidth,
      settingsOpen: false,
      notifDrawerOpen: false,
      resetConfirmOpen: false,
      browserNotifState: (typeof Notification !== 'undefined' ? Notification.permission : 'unsupported'),
      scenarioStatus: '',
      clockDraft: simNow.slice(0, 16),
      simNowValue: simNow,
      toast: '',
      toastTimer: null,
      patientMeta() {
        return this.data ? this.data.patient : initial.patient;
      },
      currentSimNow() {
        return this.data ? this.data.sim_now : this.simNowValue;
      },
      t(key) {
        return window.rejoyT(this.language, key, key);
      },
      initShell() {
        this.syncViewport();
        document.documentElement.lang = this.language;
        window.addEventListener('resize', () => this.syncViewport());
        window.addEventListener('rejoy-assistant-action', (ev) => {
          const action = ev && ev.detail;
          if (action === 'settings') this.settingsOpen = true;
          else if (action === 'notifications') this.notifDrawerOpen = true;
          else if (action === 'log' && this.switchTab) this.switchTab('log');
        });
      },
      syncViewport() {
        this.windowWidth = window.innerWidth;
        document.documentElement.dataset.rejoyMobile = this.isDesktopLayout() ? '0' : '1';
      },
      effectiveLayout() {
        if (this.layoutPreference === 'desktop' || this.layoutPreference === 'phone') {
          return this.layoutPreference;
        }
        return this.windowWidth >= 1024 ? 'desktop' : 'phone';
      },
      isDesktopLayout() {
        return this.windowWidth >= 768 && this.effectiveLayout() === 'desktop';
      },
      isWideGrid() {
        return this.isDesktopLayout() && this.windowWidth >= 768;
      },
      isDesktopPhonePreview() {
        return this.effectiveLayout() === 'phone' && this.windowWidth >= 768;
      },
      async setLayoutPreference(mode) {
        this.layoutPreference = mode;
        this.syncViewport();
        try {
          const res = await fetch(`/api/patients/${this.patientMeta().id}/settings`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ layout: mode })
          });
          if (res.ok) {
            const d = await res.json();
            if (this.data && this.data.preferences) this.data.preferences.layout = d.layout;
            this.showToast(d.toast || 'Settings saved.');
          }
        } catch (e) {}
      },
      async setLanguage(code) {
        this.language = code;
        document.documentElement.lang = code;
        window.dispatchEvent(new CustomEvent('rejoy-lang-changed', { detail: code }));
        try { localStorage.setItem('rejoy_lang', code); } catch (e) {}
        try {
          const res = await fetch(`/api/patients/${this.patientMeta().id}/settings`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ language: code })
          });
          if (res.ok) {
            const d = await res.json();
            if (this.data && this.data.preferences) this.data.preferences.language = d.language;
            this.showToast(d.toast || 'Settings saved.');
          }
        } catch (e) {}
      },
      formatDayHeader(isoDate) {
        if (!isoDate) return '';
        const d = new Date(isoDate + 'T12:00:00+05:30');
        const days = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
        const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
        return `${days[d.getDay()]} ${d.getDate()} ${months[d.getMonth()]}`;
      },
      clockLabel() {
        const s = this.currentSimNow();
        const d = new Date(s);
        const days = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
        const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
        return `${days[d.getDay()]} ${d.getDate()} ${months[d.getMonth()]} · ${s.slice(11, 16)}`;
      },
      formatFullClock() {
        return `${this.clockLabel()} IST`;
      },
      showToast(msg) {
        if (!msg) return;
        this.toast = msg;
        clearTimeout(this.toastTimer);
        this.toastTimer = setTimeout(() => { this.toast = ''; }, 4500);
      },
      speakAlert(text) {
        window.RejoyVoice && window.RejoyVoice.speak(text, this.language);
      },
      async refreshNotifications(triggerPush) {
        const prevIds = new Set((this.notifs.notifications || []).map(n => n.id));
        try {
          const res = await fetch(`/api/patients/${this.patientMeta().id}/notifications`);
          if (res.ok) {
            const next = await res.json();
            this.notifs = next;
            if (triggerPush && this.browserNotifState === 'granted') {
              const fresh = (next.notifications || []).find(n => n.category === 'session' && !prevIds.has(n.id));
              if (fresh) window.RejoyVoice.triggerBrowserNotification(fresh.title, fresh.body);
            }
          }
        } catch (e) {}
      },
      async enableBrowserNotifications() {
        if (typeof Notification === 'undefined') { this.browserNotifState = 'unsupported'; return; }
        const perm = await Notification.requestPermission();
        this.browserNotifState = perm;
        if (perm === 'granted') {
          const first = (this.notifs.notifications || []).find(n => n.category === 'session');
          if (first) window.RejoyVoice.triggerBrowserNotification(first.title, first.body);
        }
      },
      async dismissNotif(id) {
        const res = await fetch(`/api/patients/${this.patientMeta().id}/notifications/dismiss`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ notification_id: id })
        });
        if (res.ok) this.notifs = await res.json();
      },
      handleAlertAction(n) {
        this.notifDrawerOpen = false;
        if (n.category === 'medication') { window.location.href = '/medications'; return; }
        if (this.switchTab) {
          if (n.kind === 'forgot_to_log' && n.clarification_id) { this.switchTab('updates'); return; }
          const sess = (this.data && this.data.sessions || []).find(s => s.planned_session_id === n.planned_session_id);
          if (sess && this.openLogForSession) this.openLogForSession(sess);
          else this.switchTab('log');
        } else {
          window.location.href = '/patient';
        }
      },
      async _afterSim() {
        if (onRefresh) await onRefresh.call(this);
        await this.refreshNotifications(true);
      },
      async simMeeraStep1() {
        const res = await fetch('/api/sim/meera-step1', { method: 'POST' });
        const d = await res.json();
        await this._afterSim();
        this.showToast(d.toast || 'Counted once.');
      },
      async simMeeraStep2() {
        await fetch('/api/sim/meera-step2', { method: 'POST' });
        await this._afterSim();
        this.showToast('Discomfort report saved.');
      },
      async simRunMeeraFull() {
        this.scenarioStatus = 'Step 1 of 3: Resetting week…';
        await fetch('/api/sim/reset', { method: 'POST' });
        await this._afterSim();
        await new Promise(r => setTimeout(r, 700));
        this.scenarioStatus = 'Step 2 of 3: Phone uploading Monday twice…';
        const s1 = await fetch('/api/sim/meera-step1', { method: 'POST' }).then(r => r.json());
        await this._afterSim();
        this.showToast(s1.toast || 'Counted once.');
        await new Promise(r => setTimeout(r, 700));
        this.scenarioStatus = 'Step 3 of 3: Recording Tuesday discomfort report…';
        await fetch('/api/sim/meera-step2', { method: 'POST' });
        await this._afterSim();
        this.scenarioStatus = 'Scenario complete. Mon counted once; Tue needs clinician review.';
      },
      async simAdvanceEod() {
        const res = await fetch('/api/sim/advance-eod', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ patient_id: this.patientMeta().id })
        });
        const d = await res.json();
        if (d.sim_now) this.simNowValue = d.sim_now;
        await this._afterSim();
        this.clockDraft = this.currentSimNow().slice(0, 16);
        this.showToast(d.toast);
      },
      async simSweep() {
        const res = await fetch('/api/sim/sweep', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ patient_id: this.patientMeta().id })
        });
        const d = await res.json();
        await this._afterSim();
        this.showToast(d.toast);
      },
      async simReset() {
        this.resetConfirmOpen = false;
        this.scenarioStatus = '';
        if (typeof this.logResult !== 'undefined') this.logResult = null;
        await fetch('/api/sim/reset', { method: 'POST' });
        await this._afterSim();
        this.clockDraft = this.currentSimNow().slice(0, 16);
        this.showToast('Demo data reset.');
      },
      async switchDemoUser(userId) {
        const res = await fetch('/api/auth/switch', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ user_id: userId })
        });
        const d = await res.json();
        if (res.ok) window.location.href = d.redirect;
      },
      async logoutLockApp() {
        try {
          await fetch('/api/auth/logout', { method: 'POST' });
        } finally {
          window.location.href = '/';
        }
      },
      async simSetClock() {
        if (!this.clockDraft) return;
        const iso = this.clockDraft.length === 16 ? `${this.clockDraft}:00+05:30` : this.clockDraft;
        const res = await fetch('/api/sim/clock', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ sim_now: iso })
        });
        const d = await res.json();
        if (res.ok) {
          this.simNowValue = iso;
          await this._afterSim();
          this.showToast(d.toast);
        }
      },
      openResetModal() {
        this.resetConfirmOpen = true;
        this.$nextTick(() => { if (this.$refs.keepBtn) this.$refs.keepBtn.focus(); });
      }
    };
  };
})();
