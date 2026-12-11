# ============================================================
# KEYSEC Nexus Intelligence — Whisper STT Service
# File: services/whisper_service.py
# ============================================================
# Local speech-to-text using OpenAI Whisper.
# Runs 100% offline — no API calls, no data leaves the server.
# Supports audio file transcription and speaker diarization prep.
# ============================================================

import os
import time
import hashlib
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class WhisperService:
    """
    Local speech-to-text transcription service.

    Uses OpenAI Whisper running entirely on-premises.
    Supports: MP3, WAV, M4A, OGG, FLAC, MP4 audio formats.

    Model sizes (trade-off: speed vs accuracy):
        tiny   — fastest, lowest accuracy (~CPU 32x realtime)
        base   — fast, acceptable accuracy
        small  — good balance
        medium — recommended for corrections (high accuracy)
        large  — best accuracy, requires more VRAM/RAM
        large-v3 — best available, most resource intensive

    Usage:
        svc = WhisperService(app.config)
        result = svc.transcribe("/path/to/audio.mp3")
        # result = {
        #     "text": "full transcript...",
        #     "segments": [...],
        #     "language": "en",
        #     "duration": 142.3,
        #     "file_hash": "abc123...",
        # }
    """

    def __init__(self, config: dict):
        self.model_size = config.get("WHISPER_MODEL_SIZE", "medium")
        self.language   = config.get("WHISPER_LANGUAGE", "en")
        self.device     = config.get("WHISPER_DEVICE", "cpu")
        self.upload_dir = Path(config.get("UPLOAD_FOLDER", "uploads"))

        self._model = None   # Lazy-loaded on first transcription
        self._model_loaded_size = None

        logger.info(
            f"WhisperService configured | "
            f"model={self.model_size} | "
            f"device={self.device} | "
            f"language={self.language}"
        )

    # ============================================================
    # TRANSCRIPTION
    # ============================================================

    # Context hints — prepended to initial_prompt to improve accuracy
    CONTEXT_HINTS = {
        "general":    "General inmate phone call. May contain street slang and profanity.",
        "gang":       "Gang or Security Threat Group communication. Contains gang codes, sets, and street names.",
        "drug":       "Drug-related conversation. Contains drug slang, quantities, and dealing terminology.",
        "contraband": "Contraband coordination call. References to smuggling, hiding, or obtaining prohibited items.",
        "threat":     "Call containing threatening language, intimidation, or violence discussion.",
        "foreign":    "May contain non-English words, Spanish, or mixed language street slang.",
    }

    def transcribe(
        self,
        audio_path: str,
        language: str = None,
        word_timestamps: bool = True,
        task: str = "transcribe",
        context_hint: str = "general",
    ) -> dict:
        """
        Transcribe an audio file to text.

        Args:
            audio_path:       Absolute path to audio file
            language:         Language code override (default: config value)
            word_timestamps:  Include word-level timestamps
            task:             "transcribe" or "translate" (translate to English)

        Returns:
            {
                "success": True,
                "text": "full transcript text",
                "segments": [
                    {
                        "id": 0,
                        "start": 0.0,
                        "end": 5.2,
                        "text": "segment text",
                        "words": [...],  # if word_timestamps=True
                        "speaker": None, # populated by diarization
                    }
                ],
                "language": "en",
                "duration": 142.3,
                "file_hash": "sha256...",
                "model_used": "medium",
                "processing_time": 23.4,
                "word_count": 312,
            }
        """
        audio_path = Path(audio_path)

        if not audio_path.exists():
            return self._error_result(f"Audio file not found: {audio_path}")

        # Validate file type
        suffix = audio_path.suffix.lower().lstrip(".")
        allowed = {"mp3", "wav", "m4a", "ogg", "flac", "mp4", "webm"}
        if suffix not in allowed:
            return self._error_result(f"Unsupported audio format: {suffix}")

        # Compute file hash for chain-of-custody
        file_hash = self._hash_file(audio_path)

        # Find ffmpeg — check PATH, project root, and venv/Scripts
        self._ensure_ffmpeg()

        # Skip pydub conversion for MP4/M4A — pass directly to Whisper
        # Whisper handles these natively via its own ffmpeg call
        working_path = audio_path  # Pass original file directly

        t_start = time.time()
        try:
            model = self._load_model()
            lang  = language or self.language

            logger.info(f"Transcribing: {audio_path.name} ({self.model_size}, {self.device})")

            result = model.transcribe(
                str(working_path),
                language=lang if lang != "auto" else None,
                task=task,
                word_timestamps=False,
                verbose=False,
                fp16=False,
                # Initial prompt primes Whisper — combine base context with caller-specific hint
                initial_prompt=(
                    "This is a monitored phone call from a correctional facility. "
                    "Transcribe exactly what is said, word for word, including all profanity, "
                    "slang, and explicit language. Do not censor or substitute words. "
                    + self.CONTEXT_HINTS.get(context_hint, self.CONTEXT_HINTS["general"])
                ),
                condition_on_previous_text=True,  # Better continuity across segments
                no_speech_threshold=0.4,           # Lower = transcribe more, miss less
                compression_ratio_threshold=2.4,   # Higher = more tolerant of repetitive speech
                temperature=0.0,                   # 0 = greedy decode, most consistent
            )

            processing_time = round(time.time() - t_start, 2)

            # Clean up converted temp file if different from original
            if working_path != audio_path and working_path.exists():
                working_path.unlink()

            segments = self._process_segments(result.get("segments", []))

            return {
                "success": True,
                "text": result.get("text", "").strip(),
                "segments": segments,
                "language": result.get("language", lang),
                "duration": self._get_duration(segments),
                "file_hash": file_hash,
                "model_used": self.model_size,
                "processing_time": processing_time,
                "word_count": len(result.get("text", "").split()),
                "audio_file": str(audio_path.name),
            }

        except Exception as e:
            logger.error(f"Transcription failed for {audio_path}: {e}")
            return self._error_result(str(e))

    def transcribe_text_segments(
        self,
        audio_path: str,
        min_silence_duration: float = 1.0,
    ) -> list[dict]:
        """
        Transcribe and return individual speech segments for review.
        Useful for analyzing long phone calls segment by segment.
        """
        result = self.transcribe(audio_path, word_timestamps=False)
        if not result["success"]:
            return []
        return result.get("segments", [])

    # ============================================================
    # MODEL MANAGEMENT
    # ============================================================

    def _load_model(self):
        """
        Lazy-load Whisper model.
        Only loads once per service instance — subsequent calls use cache.
        """
        import whisper

        if self._model is None or self._model_loaded_size != self.model_size:
            logger.info(f"Loading Whisper model: {self.model_size} on {self.device}")
            t_start = time.time()
            self._model = whisper.load_model(self.model_size, device=self.device)
            self._model_loaded_size = self.model_size
            elapsed = round(time.time() - t_start, 2)
            logger.info(f"Whisper model '{self.model_size}' loaded in {elapsed}s")

        return self._model

    def change_model(self, model_size: str) -> None:
        """Hot-swap the Whisper model size at runtime."""
        valid_sizes = {"tiny", "base", "small", "medium", "large", "large-v2", "large-v3"}
        if model_size not in valid_sizes:
            raise ValueError(f"Invalid model size: {model_size}. Choose from {valid_sizes}")
        self.model_size = model_size
        self._model = None   # Force reload on next transcription
        logger.info(f"Whisper model changed to: {model_size}")

    def is_model_loaded(self) -> bool:
        return self._model is not None

    def check_health(self) -> dict:
        """Check if Whisper is available and the model can be loaded."""
        try:
            import whisper
            available_models = whisper.available_models()
            return {
                "ok": True,
                "model": self.model_size,
                "device": self.device,
                "model_loaded": self.is_model_loaded(),
                "available_models": list(available_models),
                "message": f"Whisper ready (model={self.model_size}, device={self.device})",
            }
        except ImportError:
            return {
                "ok": False,
                "message": "openai-whisper not installed. Run: pip install openai-whisper",
            }
        except Exception as e:
            return {"ok": False, "message": str(e)}

    # ============================================================
    # AUDIO PREPARATION
    # ============================================================

    def _ensure_ffmpeg(self) -> None:
        """
        Add common ffmpeg locations to PATH so Whisper can find it.
        Checks: system PATH, project root, venv/Scripts.
        """
        import os, sys, shutil
        if shutil.which("ffmpeg"):
            return  # Already in PATH

        # Look in common Windows locations relative to this file
        # Resolve project root from this file's location (services/whisper_service.py -> ../)
        _project_root = Path(__file__).resolve().parent.parent

        candidates = [
            _project_root / "ffmpeg.exe",                         # project root (most likely)
            Path(sys.executable).parent / "ffmpeg.exe",           # venv/Scripts/
            Path(sys.executable).parent.parent.parent / "ffmpeg.exe",  # venv parent
            Path("ffmpeg.exe"),                                    # cwd
            Path("C:/ffmpeg/bin/ffmpeg.exe"),
            Path("C:/Program Files/ffmpeg/bin/ffmpeg.exe"),
        ]
        for candidate in candidates:
            if candidate.exists():
                ffmpeg_dir = str(candidate.parent)
                os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")
                logger.info(f"Found ffmpeg at: {candidate}")
                return

        logger.warning("ffmpeg not found — MP4/M4A transcription may fail. Install ffmpeg and add to PATH.")

    def _prepare_audio(self, audio_path: Path) -> Path:
        """
        Convert audio to WAV if needed using pydub.
        Whisper accepts most formats natively, but WAV is most reliable.
        Returns working file path (may be original or temp converted file).
        """
        if audio_path.suffix.lower() in (".wav",):
            return audio_path  # Already WAV — no conversion needed

        try:
            from pydub import AudioSegment
            output_path = audio_path.with_suffix(".converted.wav")

            if audio_path.suffix.lower() == ".mp3":
                audio = AudioSegment.from_mp3(str(audio_path))
            elif audio_path.suffix.lower() == ".m4a":
                audio = AudioSegment.from_file(str(audio_path), format="m4a")
            elif audio_path.suffix.lower() in (".ogg",):
                audio = AudioSegment.from_ogg(str(audio_path))
            else:
                audio = AudioSegment.from_file(str(audio_path))

            # Normalize: mono, 16kHz (Whisper's preferred format)
            audio = audio.set_channels(1).set_frame_rate(16000)
            audio.export(str(output_path), format="wav")
            logger.debug(f"Converted {audio_path.name} → {output_path.name}")
            return output_path

        except Exception as e:
            logger.warning(f"Audio conversion failed ({e}), using original file")
            return audio_path  # Fall back to original

    # ============================================================
    # SEGMENT PROCESSING
    # ============================================================

    def _process_segments(self, raw_segments: list) -> list[dict]:
        """
        Normalize Whisper segment output.
        Prepares segments for storage and display.
        """
        segments = []
        for seg in raw_segments:
            words = []
            if "words" in seg:
                for w in seg["words"]:
                    words.append({
                        "word":  w.get("word", "").strip(),
                        "start": round(w.get("start", 0), 2),
                        "end":   round(w.get("end", 0), 2),
                        "probability": round(w.get("probability", 1.0), 3),
                    })

            segments.append({
                "id":       seg.get("id", 0),
                "start":    round(seg.get("start", 0), 2),
                "end":      round(seg.get("end", 0), 2),
                "text":     seg.get("text", "").strip(),
                "words":    words,
                "speaker":  None,        # Populated by diarization if added
                "avg_logprob": round(seg.get("avg_logprob", 0), 3),
                "no_speech_prob": round(seg.get("no_speech_prob", 0), 3),
            })

        return segments

    def _get_duration(self, segments: list[dict]) -> float:
        """Extract total audio duration from segments."""
        if not segments:
            return 0.0
        return round(max(s.get("end", 0) for s in segments), 2)

    # ============================================================
    # UTILITIES
    # ============================================================

    def _hash_file(self, path: Path) -> str:
        """SHA-256 hash of audio file for chain-of-custody."""
        sha256 = hashlib.sha256()
        try:
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    sha256.update(chunk)
            return sha256.hexdigest()
        except Exception:
            return ""

    def _error_result(self, message: str) -> dict:
        return {
            "success": False,
            "text": "",
            "segments": [],
            "language": "",
            "duration": 0.0,
            "file_hash": "",
            "model_used": self.model_size,
            "processing_time": 0.0,
            "word_count": 0,
            "error": message,
        }

    def save_transcript(
        self,
        transcript_data: dict,
        output_path: str = None,
    ) -> str:
        """
        Save a transcript dict to a JSON file.
        Returns the path of the saved file.
        """
        import json
        out = Path(output_path) if output_path else (
            self.upload_dir / f"transcript_{int(time.time())}.json"
        )
        with open(out, "w", encoding="utf-8") as f:
            json.dump(transcript_data, f, indent=2, ensure_ascii=False)
        return str(out)

    def __repr__(self) -> str:
        return f"<WhisperService model={self.model_size} device={self.device}>"
