from faster_whisper import WhisperModel

m = WhisperModel("base", device="cpu", compute_type="int8")
print("Total supported languages:", len(m.supported_languages))
print("English forced mode ready:", "en" in m.supported_languages)
