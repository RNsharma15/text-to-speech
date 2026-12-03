from pydantic import BaseModel, Field, field_validator

class TTSRequest(BaseModel):
    text: str = Field(..., max_length=500, description="Text to convert into speech")
    language: str = Field(..., min_length=2, description="Language code, e.g., en-US")
    voice: str = Field(..., min_length=2, description="Voice ID, e.g., en-US-AriaNeural")

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Text cannot be empty or whitespace only.")
        return value.strip()

class TTSResponse(BaseModel):
    success: bool
    audio_url: str

import os
import uuid

AUDIO_DIR = os.getenv("AUDIO_OUTPUT_DIR", "backend/generated_audio")

def ensure_audio_dir() -> str:
    os.makedirs(AUDIO_DIR, exist_ok=True)
    return AUDIO_DIR

def get_unique_audio_path() -> tuple[str, str]:
    ensure_audio_dir()
    filename = f"speech_{uuid.uuid4().hex[:10]}.mp3"
    filepath = os.path.join(AUDIO_DIR, filename)
    return filename, filepath

import edge_tts
from fastapi import HTTPException
from utils.file_utils import get_unique_audio_path

# Curated multi-language voices matching Section 4.2 & 4.3 of the PDF
SUPPORTED_VOICES = [
    {"language": "en-US", "language_name": "English (US)", "voice": "en-US-AriaNeural", "label": "English Female (Aria)"},
    {"language": "en-US", "language_name": "English (US)", "voice": "en-US-GuyNeural", "label": "English Male (Guy)"},
    {"language": "hi-IN", "language_name": "Hindi", "voice": "hi-IN-SwaraNeural", "label": "Hindi Female (Swara)"},
    {"language": "hi-IN", "language_name": "Hindi", "voice": "hi-IN-MadhurNeural", "label": "Hindi Male (Madhur)"},
    {"language": "gu-IN", "language_name": "Gujarati", "voice": "gu-IN-DhwaniNeural", "label": "Gujarati Female (Dhwani)"},
    {"language": "mr-IN", "language_name": "Marathi", "voice": "mr-IN-AarohiNeural", "label": "Marathi Female (Aarohi)"},
    {"language": "es-ES", "language_name": "Spanish", "voice": "es-ES-ElviraNeural", "label": "Spanish Female (Elvira)"},
    {"language": "fr-FR", "language_name": "French", "voice": "fr-FR-DeniseNeural", "label": "French Female (Denise)"},
    {"language": "de-DE", "language_name": "German", "voice": "de-DE-KatjaNeural", "label": "German Female (Katja)"},
]

def get_available_voices():
    return SUPPORTED_VOICES

async def generate_speech_file(text: str, language: str, voice: str) -> str:
    # Validate language and voice pairing (Section 14)
    valid_languages = {v["language"] for v in SUPPORTED_VOICES}
    if language not in valid_languages:
        raise HTTPException(status_code=400, detail=f"Unsupported language: {language}")

    valid_pair = any(v["language"] == language and v["voice"] == voice for v in SUPPORTED_VOICES)
    if not valid_pair:
        raise HTTPException(status_code=400, detail=f"Voice '{voice}' is invalid for language '{language}'.")

    filename, filepath = get_unique_audio_path()

    try:
        communicate = edge_tts.Communicate(text, voice)
        await communicate.save(filepath)
        return f"/audio/{filename}"
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Text-to-Speech service failed: {str(e)}")
    
from fastapi import APIRouter
from schemas.tts_schema import TTSRequest, TTSResponse
from services.tts_service import get_available_voices, generate_speech_file

router = APIRouter(prefix="/api", tags=["Text-to-Speech"])

@router.get("/health")
async def health_check():
    return {"status": "ok"}

@router.get("/voices")
async def list_voices():
    return {"voices": get_available_voices()}

@router.post("/tts", response_model=TTSResponse)
async def create_tts(payload: TTSRequest):
    audio_url = await generate_speech_file(
        text=payload.text,
        language=payload.language,
        voice=payload.voice
    )
    return TTSResponse(success=True, audio_url=audio_url)

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
from routers.tts import router as tts_router
from utils.file_utils import ensure_audio_dir

load_dotenv()

app = FastAPI(title="Text-to-Speech API", version="1.0.0")

# Configure CORS for React frontend (Section 16)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restrict to your Vercel/Netlify URL in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount generated audio files to /audio (Section 8)
audio_dir = ensure_audio_dir()
app.mount("/audio", StaticFiles(directory=audio_dir), name="audio")

app.include_router(tts_router)


import { useState, useEffect, useMemo } from "react";

const API_BASE_URL = "http://localhost:8000";
const MAX_CHARS = 500;

export default function App() {
  const [text, setText] = useState("Hello! Welcome to the Text-to-Speech App.");
  const [voices, setVoices] = useState([]);
  const [selectedLanguage, setSelectedLanguage] = useState("en-US");
  const [selectedVoice, setSelectedVoice] = useState("en-US-AriaNeural");
  const [audioUrl, setAudioUrl] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Fetch available voices on mount
  useEffect(() => {
    fetch(`${API_BASE_URL}/api/voices`)
      .then((res) => {
        if (!res.ok) throw new Error("Failed to load voices from server.");
        return res.json();
      })
      .then((data) => {
        setVoices(data.voices || []);
      })
      .catch((err) => setError(err.message));
  }, []);

  // Extract unique languages
  const languages = useMemo(() => {
    const map = new Map();
    voices.forEach((v) => map.set(v.language, v.language_name));
    return Array.from(map.entries()).map(([code, name]) => ({ code, name }));
  }, [voices]);

  // Filter voices by selected language
  const filteredVoices = useMemo(
    () => voices.filter((v) => v.language === selectedLanguage),
    [voices, selectedLanguage]
  );

  // Auto-select first voice when language changes
  const handleLanguageChange = (langCode) => {
    setSelectedLanguage(langCode);
    const firstMatch = voices.find((v) => v.language === langCode);
    if (firstMatch) setSelectedVoice(firstMatch.voice);
  };

  // Word count helper
  const wordCount = text.trim() ? text.trim().split(/\s+/).length : 0;

  // Generate Speech handler
  const handleGenerate = async (e) => {
    e.preventDefault();
    setError("");
    setAudioUrl("");

    if (!text.trim()) {
      setError("Please enter some text before generating speech.");
      return;
    }

    setLoading(true);
    try {
      const response = await fetch(`${API_BASE_URL}/api/tts`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text,
          language: selectedLanguage,
          voice: selectedVoice,
        }),
      });

      const data = await response.json();
      if (!response.ok) {
        const msg = Array.isArray(data.detail)
          ? data.detail[0]?.msg
          : data.detail || "Failed to generate audio.";
        throw new Error(msg);
      }

      setAudioUrl(`${API_BASE_URL}${data.audio_url}`);
    } catch (err) {
      setError(err.message || "Network error. Ensure the backend server is running.");
    } finally {
      setLoading(false);
    }
  };

  // Download audio handler
  const handleDownload = async () => {
    if (!audioUrl) return;
    const response = await fetch(audioUrl);
    const blob = await response.blob();
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "generated-speech.mp3";
    link.click();
    URL.revokeObjectURL(link.href);
  };

  return (
    <div className="min-h-screen bg-slate-100 flex items-center justify-center p-4">
      <div className="w-full max-w-xl bg-white rounded-2xl shadow-lg p-6 space-y-6">
        <div className="border-b pb-4">
          <h1 className="text-2xl font-bold text-slate-800 tracking-tight">
            TEXT TO SPEECH
          </h1>
          <p className="text-sm text-slate-500">
            Convert written text into natural-sounding audio
          </p>
        </div>

        {/* ErrorMessage Component */}
        {error && (
          <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg text-sm">
            {error}
          </div>
        )}

        <form onSubmit={handleGenerate} className="space-y-4">
          {/* TextInput Component */}
          <div>
            <div className="flex justify-between items-center mb-1">
              <label className="text-sm font-medium text-slate-700">
                Enter your text:
              </label>
              {text && (
                <button
                  type="button"
                  onClick={() => {
                    setText("");
                    setAudioUrl("");
                    setError("");
                  }}
                  className="text-xs text-slate-500 hover:text-red-600"
                >
                  Clear Text
                </button>
              )}
            </div>
            <textarea
              rows={5}
              maxLength={MAX_CHARS}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Type or paste your text here..."
              className="w-full rounded-lg border border-slate-300 p-3 text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <div className="flex justify-between text-xs text-slate-500 mt-1">
              <span>Words: {wordCount}</span>
              <span>
                Characters: {text.length}/{MAX_CHARS}
              </span>
            </div>
          </div>

          {/* LanguageSelector & VoiceSelector Components */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1">
                Language:
              </label>
              <select
                value={selectedLanguage}
                onChange={(e) => handleLanguageChange(e.target.value)}
                className="w-full rounded-lg border border-slate-300 p-2.5 text-slate-800 bg-white focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                {languages.map((lang) => (
                  <option key={lang.code} value={lang.code}>
                    {lang.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1">
                Voice:
              </label>
              <select
                value={selectedVoice}
                onChange={(e) => setSelectedVoice(e.target.value)}
                className="w-full rounded-lg border border-slate-300 p-2.5 text-slate-800 bg-white focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                {filteredVoices.map((v) => (
                  <option key={v.voice} value={v.voice}>
                    {v.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* GenerateButton Component */}
          <button
            type="submit"
            disabled={loading}
            className="w-full bg-blue-600 hover:bg-blue-700 disabled:bg-blue-400 text-white font-semibold py-3 rounded-lg transition cursor-pointer"
          >
            {loading ? "Generating Speech..." : "Generate Speech"}
          </button>
        </form>

        {/* AudioPlayer & DownloadButton Components */}
        {audioUrl && (
          <div className="border-t pt-5 space-y-3">
            <h2 className="text-sm font-semibold text-slate-700">
              Generated Audio
            </h2>
            <audio controls autoPlay src={audioUrl} className="w-full" />
            <button
              type="button"
              onClick={handleDownload}
              className="w-full bg-emerald-600 hover:bg-emerald-700 text-white font-medium py-2.5 rounded-lg transition cursor-pointer"
            >
              Download Audio (MP3)
            </button>
          </div>
        )}
      </div>
    </div>
  );
}