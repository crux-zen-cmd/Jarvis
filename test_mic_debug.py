"""
Quick diagnostic: tests mic input + Google speech recognition.
Run with: py -3.11 test_mic_debug.py
"""
import sys
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

print("=" * 60)
print("  JARVIS MICROPHONE & SPEECH DIAGNOSTIC")
print("=" * 60)

# ── Step 1: Check PyAudio availability ─────────────────────
print("\n[1] Checking PyAudio ...")
try:
    import pyaudio
    pa = pyaudio.PyAudio()
    print(f"    PyAudio version: {pyaudio.__version__}")
    default_input = pa.get_default_input_device_info()
    print(f"    Default input device: [{default_input['index']}] {default_input['name']}")
    print(f"    Channels: {default_input['maxInputChannels']}, Rate: {int(default_input['defaultSampleRate'])}Hz")
    
    # List all input devices
    print("\n    All input devices:")
    for i in range(pa.get_device_count()):
        info = pa.get_device_info_by_index(i)
        if info['maxInputChannels'] > 0:
            print(f"      [{i}] {info['name']} (ch={info['maxInputChannels']}, rate={int(info['defaultSampleRate'])}Hz)")
    pa.terminate()
    HAS_PYAUDIO = True
except Exception as e:
    print(f"    PyAudio NOT available: {e}")
    HAS_PYAUDIO = False

# ── Step 2: Check speech_recognition ───────────────────────
print("\n[2] Checking speech_recognition ...")
try:
    import speech_recognition as sr
    print(f"    speech_recognition version: {sr.__version__}")
    
    # List microphones
    mics = sr.Microphone.list_microphone_names()
    print(f"    Found {len(mics)} microphone(s):")
    for i, name in enumerate(mics[:10]):  # Show first 10
        print(f"      [{i}] {name}")
except Exception as e:
    print(f"    speech_recognition error: {e}")

# ── Step 3: Record 3 seconds and check audio levels ───────
print("\n[3] Recording 3 seconds of audio to check levels ...")
try:
    recognizer = sr.Recognizer()
    with sr.Microphone() as source:
        print(f"    Using mic: device_index={source.device_index}")
        print("    Adjusting for ambient noise (1s) ...")
        recognizer.adjust_for_ambient_noise(source, duration=1)
        print(f"    Energy threshold after calibration: {recognizer.energy_threshold:.1f}")
        
        print("    >>> SPEAK NOW (recording for 5 seconds) <<<")
        try:
            audio = recognizer.listen(source, timeout=6, phrase_time_limit=5)
            raw_data = audio.get_raw_data()
            print(f"    Captured audio: {len(raw_data)} bytes, sample_rate={audio.sample_rate}, sample_width={audio.sample_width}")
            
            # Check audio levels
            import struct
            samples = struct.unpack(f"<{len(raw_data)//2}h", raw_data)
            peak = max(abs(s) for s in samples)
            rms = (sum(s*s for s in samples) / len(samples)) ** 0.5
            print(f"    Peak amplitude: {peak} / 32767")
            print(f"    RMS level: {rms:.1f}")
            
            if peak < 100:
                print("    ⚠ WARNING: Audio is nearly silent! Microphone may not be working.")
                print("       → Check Windows Settings > Privacy > Microphone access")
                print("       → Check Sound settings > Input device selection")
            elif peak < 1000:
                print("    ⚠ WARNING: Audio levels very low. Try speaking louder or moving closer.")
            else:
                print("    ✓ Audio levels look good!")
            
            # ── Step 4: Try Google recognition ─────────────────
            print("\n[4] Sending audio to Google Speech API ...")
            for lang in ["en-IN", "en-US"]:
                try:
                    text = recognizer.recognize_google(audio, language=lang)
                    print(f"    ✓ Recognized ({lang}): \"{text}\"")
                    break
                except sr.UnknownValueError:
                    print(f"    ✗ Google couldn't understand audio ({lang})")
                except sr.RequestError as e:
                    print(f"    ✗ Google API error ({lang}): {e}")
                    break
        except sr.WaitTimeoutError:
            print("    ✗ Timeout - no speech detected within 6 seconds")
            print("       → Is your microphone plugged in and enabled?")
            print("       → Check Windows Settings > System > Sound > Input")
        
except Exception as e:
    print(f"    Error during recording: {type(e).__name__}: {e}")
    import traceback
    traceback.print_exc()

print("\n" + "=" * 60)
print("  DIAGNOSTIC COMPLETE")
print("=" * 60)
input("\nPress Enter to exit...")
