import sounddevice as sd
import numpy as np
import speech_recognition as sr
import wave

dev = 0
rate = 44100
duration = 4.0

print(f"Recording {duration}s from device {dev} ({sd.query_devices(dev)['name']})...")
print("PLEASE SPEAK NOW (say: 'hello jarvis')...")

data = sd.rec(int(duration * rate), samplerate=rate, channels=1, dtype='int16', device=dev)
sd.wait()

rms = float(np.sqrt(np.mean(data.astype(np.float32) ** 2)))
peak = float(np.max(np.abs(data)))
print(f"Recording finished! RMS: {rms:.2f}, Peak: {peak:.1f}")

# Save to wav
with wave.open("scratch_test.wav", "wb") as wf:
    wf.setnchannels(1)
    wf.setsampwidth(2)
    wf.setframerate(rate)
    wf.writeframes(data.tobytes())

# Recognize
r = sr.Recognizer()
audio = sr.AudioData(data.tobytes(), rate, 2)
print("Sending to Google Speech API...")
for lang in ["en-in", "en-US"]:
    try:
        text = r.recognize_google(audio, language=lang)
        print(f"Recognized with {lang}: '{text}'")
        break
    except sr.UnknownValueError:
        print(f"Google didn't understand audio with {lang}")
    except Exception as e:
        print(f"Error with {lang}: {e}")
