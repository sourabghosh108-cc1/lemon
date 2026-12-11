import sounddevice as sd
import soundfile as sf

DEVICE = 1
RATE = 16000
DURATION = 5

print("Recording from:", sd.query_devices(DEVICE)["name"])
print("Speak for 5 seconds...")

try:
    audio = sd.rec(
        int(DURATION * RATE),
        samplerate=RATE,
        channels=1,
        dtype="float32",
        device=DEVICE
    )

    sd.wait()

    sf.write("mic_test.wav", audio, RATE)

    print("SUCCESS: Saved mic_test.wav")

except Exception as e:
    print("MICROPHONE ERROR:")
    print(repr(e))
