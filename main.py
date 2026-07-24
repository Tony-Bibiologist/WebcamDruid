"""WebcamDruid entry point."""


from __future__ import annotations


import argparse

import logging

import logging.handlers

import signal

import sys

import threading

from concurrent.futures import Future

from pathlib import Path

from typing import Any


import yaml


from src.compositor.engine import CompositorEngine, create_engine_from_config, load_config

from src.compositor.indicators import IndicatorState

from src.control.web_ui import WebControlPanel

from src.generator.cache import ObjectCache

from src.generator.pipeline import ImageGenerator

from src.generator.postprocess import PostProcessor

from src.generator.styles import StyleManager

from src.output.overlay import OverlayServer
from src.output.virtual_cam import VirtualCamera

from src.parser.command_parser import Command, CommandParser

from src.parser.size_classifier import SizeClassifier, SizeClassifierConfig

from src.testing.mocks import (

    MockImageGenerator,

    MockPostProcessor,

    MockSizeClassifier,

    MockTranscriber,

)

from src.voice.listener import VoiceListener

from src.voice.transcriber import Transcriber


logger = logging.getLogger(__name__)


PROJECT_ROOT = Path(__file__).resolve().parent

DEFAULT_MOCK_OBJECT = PROJECT_ROOT / "tests" / "fixtures" / "test_object.png"

LOG_DIR = PROJECT_ROOT / "logs"



class WebcamDruidApp:

    """Orchestrates voice, generation, compositor, and virtual camera output."""


    def __init__(self, config_path: str | Path = "config.yaml") -> None:

        self.config_path = Path(config_path)

        self.config = load_config(self.config_path)

        self._config_overrides: dict[str, object] = {}


        self.compositor: CompositorEngine | None = None

        self.virtual_cam: VirtualCamera | None = None

        self.voice: VoiceListener | None = None

        self.parser: CommandParser | None = None

        self.size_classifier: SizeClassifier | MockSizeClassifier | None = None

        self.generator: ImageGenerator | MockImageGenerator | None = None

        self.post_processor: PostProcessor | MockPostProcessor | None = None

        self.style_manager: StyleManager | None = None

        self.cache: ObjectCache | None = None

        self.web_ui: WebControlPanel | None = None
        self.overlay_server = OverlayServer()


        self._processing = False

        self._processing_lock = threading.Lock()

        self._active_config: dict[str, Any] = {}


    def _apply_overrides(self, overrides: dict[str, object] | None = None) -> dict[str, Any]:

        config = yaml.safe_load(yaml.dump(self.config))

        merged = {**self._config_overrides, **(overrides or {})}

        for dotted_key, value in merged.items():

            parts = dotted_key.split(".")

            node = config

            for part in parts[:-1]:

                node = node.setdefault(part, {})

            node[parts[-1]] = value

        return config


    def _is_test_mode(self, config: dict[str, Any]) -> bool:

        testing = config.get("testing", {})

        return bool(testing.get("use_test_mocks", False))


    def _build_modules(self, config: dict[str, Any]) -> None:

        test_mode = self._is_test_mode(config)

        testing = config.get("testing", {})

        sizing_cfg = config.get("sizing", {})

        generator_cfg = config.get("generator", {})

        voice_cfg = config.get("voice", {})


        self.compositor = create_engine_from_config(
            config,
            overlay_server=self.overlay_server,
        )
        self.virtual_cam = self.compositor.virtual_cam


        self.parser = CommandParser()

        self.style_manager = StyleManager()


        if test_mode:

            mock_size = int(testing.get("mock_object_size", sizing_cfg.get("default_size", 256)))

            self.size_classifier = MockSizeClassifier(size=mock_size)

        else:

            self.size_classifier = SizeClassifier(

                SizeClassifierConfig.from_dict(sizing_cfg),

            )


        cache_enabled = bool(generator_cfg.get("cache_enabled", True)) and not test_mode

        self.cache = ObjectCache(

            cache_dir=generator_cfg.get("cache_dir", "cache"),

            max_items=int(generator_cfg.get("cache_max_items", 100)),

            enabled=cache_enabled,

        )


        if test_mode:

            image_path = testing.get("mock_object_image_path", str(DEFAULT_MOCK_OBJECT))

            self.generator = MockImageGenerator(image_path)

            self.post_processor = MockPostProcessor()

        else:

            self.generator = ImageGenerator(
                generator_cfg,
                style_manager=self.style_manager,
                on_progress=self.overlay_server.broadcast_progress,
            )

            self.post_processor = PostProcessor()


        if test_mode:

            transcript = testing.get("mock_transcript", "summon a cat center")

            transcriber = MockTranscriber(text=transcript)

        else:
            try:
                import faster_whisper  # noqa: F401
            except ImportError:
                logger.warning(
                    "faster-whisper not installed; using mock transcriber "
                    "that returns 'summon a cat center'"
                )
                transcriber = MockTranscriber(text="summon a cat center")
            else:
                transcriber = Transcriber(
                    model_size=voice_cfg.get("whisper_model", "base"),
                    language=voice_cfg.get("language", "en"),
                    device=voice_cfg.get("whisper_device", "cpu"),
                    compute_type="int8" if voice_cfg.get("whisper_device", "cpu") == "cpu" else "float16",
                )


        self.voice = VoiceListener(
            config=config,
            transcriber=transcriber,
            on_transcription=self._on_transcription,
            on_transcription_error=self._on_transcription_error,
            on_listening_start=self._on_listening_start,
            on_listening_stop=self._on_listening_stop,
            synthetic_mode=bool(testing.get("use_synthetic_audio", False)),
            synthetic_audio_path=testing.get("synthetic_audio_path") or None,
            wake_word_enabled=not test_mode,
            push_to_talk_enabled=True,
        )


    def start(self, config_overrides: dict[str, object] | None = None) -> None:

        print("\n  [1/6] Loading configuration...")
        self._active_config = self._apply_overrides(config_overrides)
        print("        Done.")

        print("  [2/6] Building modules (voice, generator, parser)...")
        self._build_modules(self._active_config)
        print("        Done.")

        assert self.compositor is not None
        assert self.voice is not None

        output_mode = self._active_config.get("output", {}).get("mode", "overlay")
        if output_mode != "overlay":
            print("  [3/6] Checking webcam access...")
            self.compositor.preflight_check()
            print("        Webcam OK.")
        else:
            print("  [3/6] Overlay mode -- no webcam needed from WebcamDruid.")

        print("  [4/6] Starting compositor thread...")
        self.compositor.start()
        print("        Compositor running.")

        print("  [5/6] Starting voice listener...")
        self.voice.start()
        mic_ok = not getattr(self.voice, '_mic_disabled', False)
        if mic_ok:
            print("        Microphone ready.")
        else:
            print("        [!!] Microphone NOT available. Install 'sounddevice': pip install sounddevice")

        if hasattr(self.voice, 'transcriber') and hasattr(self.voice.transcriber, 'warmup'):
            print("        Pre-loading speech recognition model...")
            try:
                self.voice.transcriber.warmup()
                print("        Whisper model loaded (responses will be instant).")
            except Exception as exc:
                print(f"        [!!] Could not pre-load whisper: {exc}")
                logger.warning("Whisper warmup failed: %s", exc)

        print("  [6/6] Starting web server (overlay + dashboard)...")
        control_cfg = self._active_config.get("control", {})
        web_enabled = bool(control_cfg.get("web_ui_enabled", False))
        if web_enabled or output_mode == "overlay":
            self.web_ui = WebControlPanel(
                app=self,
                overlay_server=self.overlay_server,
                host=str(control_cfg.get("web_ui_host", "127.0.0.1")),
                port=int(control_cfg.get("web_ui_port", 8765)),
            )
            self.web_ui.start()
            print(f"        Web server on port {self.web_ui.port}.")
        else:
            print("        Skipped (not in overlay mode and web UI disabled).")

        if self.generator is not None and hasattr(self.generator, 'warmup'):
            import time as _t
            print("\n  [WARMUP] Pre-loading image generation model...")
            print("           (First time ~60s, subsequent starts ~15s)")
            t0 = _t.time()
            try:
                self.generator.warmup()
                elapsed = _t.time() - t0
                print(f"           SDXL model ready in {elapsed:.0f}s.")
            except Exception as exc:
                print(f"           [!!] Model warmup failed: {exc}")
                logger.warning("Generator warmup failed: %s", exc)

        if self.post_processor is not None and hasattr(self.post_processor, 'warmup'):
            print("           Pre-loading background removal model...")
            try:
                self.post_processor.warmup()
                print("           Background removal ready.")
            except Exception as exc:
                print(f"           [!!] Background removal unavailable: {exc}")
                logger.warning("PostProcessor warmup failed: %s", exc)

        print("           All models loaded. Voice commands will be fast now.")

        print("\n  All systems go!\n")
        logger.info("WebcamDruid started")


    def stop(self) -> None:

        if self.web_ui is not None:

            self.web_ui.stop()

            self.web_ui = None


        if self.voice is not None:

            self.voice.stop()

            self.voice = None


        if self.compositor is not None:
            self.compositor.stop()
            if self.compositor.mode == "composite":
                self.compositor.frame_source.release()
            self.compositor = None


        if self.virtual_cam is not None:

            self.virtual_cam.close()

            self.virtual_cam = None


        if self.generator is not None:

            shutdown = getattr(self.generator, "shutdown", None)

            if callable(shutdown):

                shutdown()

            self.generator = None


        self.post_processor = None

        self.parser = None

        self.size_classifier = None

        self.style_manager = None

        self.cache = None

        logger.info("WebcamDruid stopped")


    def get_status(self) -> dict[str, Any]:

        active_objects: list[dict[str, Any]] = []

        if self.compositor is not None:

            for obj in self.compositor.objects:

                active_objects.append(

                    {

                        "name": obj.name,

                        "position": obj.position,

                        "size": obj.size,

                        "persistent": obj.persistent,

                        "fade_state": obj.fade_state.value,

                    }

                )


        queue_length = 0

        if self.generator is not None and hasattr(self.generator, "queue_length"):

            queue_length = self.generator.queue_length


        voice_mode = "disabled"

        if self.voice is not None:

            if self.voice.synthetic_mode:

                voice_mode = "synthetic"

            elif self.voice.push_to_talk_enabled and self.voice.wake_word_enabled:

                voice_mode = "push-to-talk + wake-word"

            elif self.voice.push_to_talk_enabled:

                voice_mode = "push-to-talk"

            elif self.voice.wake_word_enabled:

                voice_mode = "wake-word"


        fps = 0.0
        if self.compositor is not None and self.compositor.mode == "composite":
            fps = round(self.compositor.current_fps, 1)


        generator_cfg = self._active_config.get("generator", {})

        return {
            "active_objects": active_objects,
            "generator_queue_length": queue_length,
            "voice_mode": voice_mode,
            "fps": fps,
            "processing": self._processing,
            "default_style": generator_cfg.get("default_style", "sticker"),
            "cache_size": self.cache.size if self.cache is not None else 0,
            "output_mode": self._active_config.get("output", {}).get("mode", "overlay"),
            "overlay_url": self._overlay_url(),
        }

    def _overlay_url(self) -> str | None:
        if self.web_ui is None:
            return None
        control_cfg = self._active_config.get("control", {})
        host = control_cfg.get("web_ui_host", "127.0.0.1")
        return f"http://{host}:{self.web_ui.port}/overlay"


    def get_available_styles(self) -> list[str]:

        if self.style_manager is not None:

            return self.style_manager.preset_names

        return StyleManager().preset_names


    def summon_manual(

        self,

        object_name: str,

        position: str = "center",

        style: str | None = None,

        size: str | None = None,

    ) -> None:

        if not object_name.strip():

            raise ValueError("object_name is required")


        command = Command(

            action="summon",

            object_name=object_name.strip(),

            position=position,

            size_override=size,

        )

        if style:

            self._set_nested_config("generator.default_style", style)

        logger.info("Manual summon requested: %s at %s", object_name, position)

        self.handle_command(command)


    def remove_manual(self, object_name: str) -> bool:

        if self.compositor is None:

            return False

        removed = self.compositor.remove_object(object_name)

        if removed:

            logger.info("Removed object '%s' via control panel", object_name)

        return removed


    def clear_all(self) -> None:

        if self.compositor is not None:

            self.compositor.clear_all()

            logger.info("Cleared all objects via control panel")


    def update_runtime_config(self, updates: dict[str, Any]) -> dict[str, Any]:

        applied: dict[str, Any] = {}

        for key, value in updates.items():

            self._set_nested_config(key, value)

            applied[key] = value

        self._apply_runtime_config()

        logger.info("Runtime config updated: %s", list(applied.keys()))

        return applied


    def _set_nested_config(self, dotted_key: str, value: Any) -> None:

        parts = dotted_key.split(".")

        node = self._active_config

        for part in parts[:-1]:

            node = node.setdefault(part, {})

        node[parts[-1]] = value


    def _apply_runtime_config(self) -> None:

        if self.compositor is None:

            return

        comp = self._active_config.get("compositor", {})

        if "default_fade_duration" in comp:

            self.compositor.default_fade_duration = float(comp["default_fade_duration"])

        if "fade_in_time" in comp:

            self.compositor.fade_in_time = float(comp["fade_in_time"])

        if "fade_out_time" in comp:

            self.compositor.fade_out_time = float(comp["fade_out_time"])

        if "show_status_indicator" in comp:

            self.compositor.show_status_indicator = bool(comp["show_status_indicator"])


    def _on_listening_start(self) -> None:

        print("  >> [LISTENING] Microphone active -- speak your command now...")
        self.overlay_server.broadcast_progress("listening", "Listening... speak now")

        if self.compositor is None:

            return

        with self._processing_lock:

            if not self._processing:

                self.compositor.set_indicator_state(IndicatorState.LISTENING)


    def _on_listening_stop(self) -> None:

        print("  >> [PROCESSING] Microphone released -- transcribing audio...")
        self.overlay_server.broadcast_progress("transcribing", "Transcribing your voice...")

        if self.compositor is None:

            return

        with self._processing_lock:

            if not self._processing:

                self.compositor.set_indicator_state(IndicatorState.IDLE)


    def _on_transcription_error(self) -> None:

        print("  >> [ERROR] Voice transcription failed. Try again.")
        self.overlay_server.broadcast_progress("error", "Transcription failed -- try again")
        logger.warning("Voice transcription failed")

        if self.compositor is not None:

            self.compositor.set_indicator_state(IndicatorState.ERROR)


    def _on_transcription(self, text: str) -> None:

        print(f'  >> [HEARD] "{text}"')
        self.overlay_server.broadcast_progress("heard", f'"{text}"')

        if self.parser is None:

            return


        command = self.parser.parse(text)

        if command is None:

            print(f"  >> [??] Could not parse command from: \"{text}\"")
            self.overlay_server.broadcast_progress("error", f'Could not understand: "{text}"')
            logger.warning("Unrecognized command: %s", text)

            if self.compositor is not None:

                self.compositor.set_indicator_state(IndicatorState.ERROR)

            return


        print(f"  >> [CMD] {command.action.upper()}: '{command.object_name or ''}' at {command.position}")
        self.overlay_server.broadcast_progress("command", f"{command.action.upper()}: '{command.object_name}' at {command.position}")
        logger.info("Command parsed: %s", command)

        self.handle_command(command)


    def handle_command(self, command: Command) -> None:

        if self.compositor is None or self.generator is None:

            return


        if command.action == "clear":

            self.compositor.clear_all()
            print("  >> [CLEAR] All objects removed from scene.")
            self.overlay_server.broadcast_progress("done", "Scene cleared")
            logger.info("Cleared all objects")

            return


        if command.action == "remove":

            if command.object_name:

                self.compositor.remove_object(command.object_name)
                print(f"  >> [REMOVE] '{command.object_name}' removed from scene.")
                self.overlay_server.broadcast_progress("done", f"Removed '{command.object_name}'")
                logger.info("Removed object '%s'", command.object_name)

            return


        if command.action != "summon" or not command.object_name:

            return


        size = self._resolve_size(command)

        style = self._active_config.get("generator", {}).get("default_style", "sticker")


        cached = self._get_cached_rgba(command.object_name, style, size)

        if cached is not None:
            print(f"  >> [CACHE HIT] '{command.object_name}' found in cache, placing instantly.")
            self.overlay_server.broadcast_progress("done", f"'{command.object_name}' (from cache)")
            self._add_summoned_object(command, cached, size, from_cache=True)

            return


        with self._processing_lock:

            self._processing = True

        if self.compositor is not None:

            self.compositor.set_indicator_state(IndicatorState.PROCESSING)

        print(f"  >> [GENERATING] Creating '{command.object_name}' (style={style}, size={size}px)...")
        print( "     This may take 5-15 seconds on first run (model loading).")
        self.overlay_server.broadcast_progress("generating", f"Creating '{command.object_name}'...")
        logger.info("Generation started for '%s' (style=%s)", command.object_name, style)

        future = self.generator.submit(command.object_name, style, size)

        future.add_done_callback(

            lambda f, cmd=command, pixel_size=size, style_name=style: self._on_generation_complete(

                f, cmd, pixel_size, style_name

            )

        )


    def _get_cached_rgba(self, object_name: str, style: str, pixel_size: int) -> Any | None:

        if self.cache is None or self.post_processor is None:

            return None

        cached = self.cache.get(object_name, style)

        if cached is None:

            return None

        resize = getattr(self.post_processor, "resize_rgba", None)

        if callable(resize):

            return resize(cached, pixel_size)

        return MockPostProcessor.resize_rgba(cached, pixel_size)


    def _resolve_size(self, command: Command) -> int:

        sizing_cfg = self._active_config.get("sizing", {})

        size_map = sizing_cfg.get("size_map", {})


        if command.size_override:

            return SizeClassifier.label_to_pixels(command.size_override, size_map)


        method = sizing_cfg.get("method", "llm")

        if method == "fixed":

            return int(sizing_cfg.get("default_size", 256))


        if method == "voice-only" and not command.size_override:

            return int(sizing_cfg.get("default_size", 256))


        assert self.size_classifier is not None

        return self.size_classifier.classify(command.object_name or "")


    def _on_generation_complete(

        self,

        future: Future[Any],

        command: Command,

        pixel_size: int,

        style: str,

    ) -> None:

        try:

            image = future.result()

            assert self.post_processor is not None

            assert self.compositor is not None


            remove_bg = getattr(self.post_processor, "remove_background", None)

            if callable(remove_bg):

                raw_rgba = remove_bg(image)

                if self.cache is not None:

                    self.cache.put(command.object_name or "object", style, raw_rgba)

                rgba = self.post_processor.resize_rgba(raw_rgba, pixel_size)

            else:

                rgba = self.post_processor.process(image, pixel_size)


            self._add_summoned_object(command, rgba, pixel_size, from_cache=False)
            print(f"  >> [DONE] '{command.object_name}' placed at {command.position}!")
            self.overlay_server.broadcast_progress("done", f"'{command.object_name}' summoned!")
            logger.info("Generation completed for '%s'", command.object_name)

        except Exception:
            print(f"  >> [ERROR] Failed to generate '{command.object_name}'. Check logs for details.")
            self.overlay_server.broadcast_progress("error", f"Failed to create '{command.object_name}'")
            logger.exception("Failed to summon '%s'", command.object_name)

            if self.compositor is not None:

                self.compositor.set_indicator_state(IndicatorState.ERROR)

        finally:

            with self._processing_lock:

                self._processing = False

            if self.compositor is not None and self.compositor.indicator.state != IndicatorState.ERROR:

                self.compositor.set_indicator_state(IndicatorState.IDLE)


    def _add_summoned_object(

        self,

        command: Command,

        rgba: Any,

        pixel_size: int,

        *,

        from_cache: bool,

    ) -> None:

        if self.compositor is None:

            return


        duration = command.duration

        if duration == float("inf"):

            duration = self.compositor.default_fade_duration


        self.compositor.add_object(

            name=command.object_name or "object",

            image=rgba,

            position=command.position,

            size=pixel_size,

            duration=duration,

            persistent=command.persistent,

        )

        source = "cache" if from_cache else "generation"

        logger.info(

            "Summoned '%s' at %s (%dpx) via %s",

            command.object_name,

            command.position,

            pixel_size,

            source,

        )



def setup_logging(config: dict[str, Any] | None = None, verbose: bool = False) -> None:

    log_cfg = (config or {}).get("logging", {})

    level_name = str(log_cfg.get("level", "DEBUG" if verbose else "INFO")).upper()

    level = getattr(logging, level_name, logging.INFO)


    log_file = log_cfg.get("log_file", "logs/webcamdruid.log")

    log_path = Path(log_file)

    if not log_path.is_absolute():

        log_path = PROJECT_ROOT / log_path

    log_path.parent.mkdir(parents=True, exist_ok=True)


    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    root = logging.getLogger()

    root.handlers.clear()

    root.setLevel(level)


    console = logging.StreamHandler(sys.stdout)

    console.setFormatter(formatter)

    root.addHandler(console)


    max_bytes = int(log_cfg.get("max_bytes", 10 * 1024 * 1024))

    backup_count = int(log_cfg.get("backup_count", 3))

    file_handler = logging.handlers.RotatingFileHandler(

        log_path,

        maxBytes=max_bytes,

        backupCount=backup_count,

        encoding="utf-8",

    )

    file_handler.setFormatter(formatter)

    root.addHandler(file_handler)



def _print_startup_banner(config: dict[str, Any], app: WebcamDruidApp) -> None:

    voice = config.get("voice", {})

    generator = config.get("generator", {})

    output = config.get("output", {})
    control = config.get("control", {})
    comp = config.get("compositor", {})
    output_mode = output.get("mode", "overlay")

    port = 8765
    if app.web_ui is not None:
        port = app.web_ui.port
    host = control.get("web_ui_host", "127.0.0.1")

    lines = [
        "",
        "  +============================================+",
        "  |            WebcamDruid v1.0                |",
        "  +============================================+",
        "",
        "  SYSTEM STATUS:",
        f"    [OK] Output mode:  {output_mode}",
    ]

    if output_mode == "overlay":
        lines.append(f"    [OK] Overlay URL:  http://{host}:{port}/overlay")
        lines.append(f"    [OK] Dashboard:    http://{host}:{port}")
        lines.append( "    [OK] Your webcam stays as a separate OBS source")
        lines.append( "")
        lines.append( "  +--------------------------------------------+")
        lines.append( "  | OBS SETUP (do this once):                   |")
        lines.append( "  |                                            |")
        lines.append( "  | 1. Keep your webcam as a Video Capture src |")
        lines.append(f"  | 2. Add Browser Source:                      |")
        lines.append(f"  |    URL: http://{host}:{port}/overlay")
        lines.append( "  |    Width: 1280  Height: 720                |")
        lines.append( "  |    Custom CSS: (leave empty)               |")
        lines.append( "  | 3. Drag Browser Source ABOVE webcam        |")
        lines.append( "  +--------------------------------------------+")
    else:
        lines.append(f"    [..] Webcam index: {comp.get('webcam_index', 0)} @ {comp.get('fps', 30)} fps")
        device_name = _virtual_cam_device_name(app.virtual_cam)
        if device_name:
            lines.append(f"    [OK] Virtual cam:  {device_name}")
        else:
            lines.append( "    [!!] Virtual cam:  not available")

    ptt_key = voice.get("push_to_talk_key", "f5").upper()
    voice_ok = app.voice is not None and not getattr(app.voice, '_mic_disabled', False)
    lines.append("")
    lines.append("  VOICE CONTROL:")
    lines.append(f"    [{'OK' if voice_ok else '!!'}] Microphone:   {'ready' if voice_ok else 'NOT available (check sounddevice)'}")
    lines.append(f"    [OK] Push-to-talk: hold {ptt_key}, speak, release")
    lines.append(f"    [--] Wake word:    disabled (no model for 'summon')")
    lines.append("")
    lines.append("  HOW TO USE:")
    lines.append(f"    1. Hold the {ptt_key} key on your keyboard")
    lines.append( "    2. Say a command, for example:")
    lines.append( '       "summon a dragon top-left"')
    lines.append( '       "put a castle center and keep it"')
    lines.append( '       "remove dragon"')
    lines.append( '       "clear all"')
    lines.append(f"    3. Release {ptt_key} -- object will appear in ~5-15 seconds")
    lines.append("")
    lines.append(f"  MODEL: {generator.get('model', 'sdxl-turbo')} | STYLE: {generator.get('default_style', 'sticker')}")
    lines.append("")
    lines.append("  Press Ctrl+C to stop.")
    lines.append("  ============================================")
    lines.append("")

    print("\n".join(lines))



def _virtual_cam_device_name(virtual_cam: VirtualCamera | None) -> str | None:

    if virtual_cam is None:

        return None

    cam = getattr(virtual_cam, "_cam", None)

    if cam is not None:

        device = getattr(cam, "device", None)

        if device:

            return str(device)

    if virtual_cam.test_mode:

        return "test-mode (buffer only)"

    return None



def list_cameras() -> None:
    """Probe available webcam devices and print results."""
    import cv2
    print("\n  Scanning for available cameras (this may take a few seconds)...\n")
    found = []
    for i in range(10):
        cap = cv2.VideoCapture(i)
        if cap.isOpened():
            ok, _ = cap.read()
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            status = "OK (readable)" if ok else "OPENED but cannot read (in use by another app?)"
            found.append((i, w, h, status))
            cap.release()
    if not found:
        print("  No cameras found. Check that a webcam is connected.")
        print("  If using a phone as webcam (DroidCam/Iriun), make sure it's running.")
    else:
        print(f"  Found {len(found)} camera(s):\n")
        for idx, w, h, status in found:
            marker = " <-- recommended" if status.startswith("OK") and w >= 1280 else ""
            print(f"    Index {idx}: {w}x{h} — {status}{marker}")
        print("\n  Set 'compositor.webcam_index' in config.yaml to the index you want.")
        print("  IMPORTANT: Close OBS before starting WebcamDruid (exclusive webcam access).")
        print("  Then add WebcamDruid's virtual camera in OBS after it starts.")
    print()


def main() -> int:

    parser = argparse.ArgumentParser(description="WebcamDruid — voice-triggered overlay")

    parser.add_argument(

        "--config",

        default="config.yaml",

        help="Path to configuration file",

    )

    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")

    parser.add_argument("--list-cameras", action="store_true", help="List available webcams and exit")

    args = parser.parse_args()

    if args.list_cameras:
        list_cameras()
        return 0

    config = load_config(args.config)

    setup_logging(config, verbose=args.verbose)

    app = WebcamDruidApp(config_path=args.config)


    shutting_down = False


    def _shutdown(signum: int, frame: object) -> None:

        nonlocal shutting_down

        if shutting_down:

            return

        shutting_down = True

        logger.info("Received signal %s, shutting down gracefully", signum)

        app.stop()

        sys.exit(0)


    signal.signal(signal.SIGINT, _shutdown)

    if hasattr(signal, "SIGTERM"):

        signal.signal(signal.SIGTERM, _shutdown)


    app.start(config_overrides={})

    _print_startup_banner(app._active_config, app)


    try:

        if app.compositor is not None and app.compositor._thread is not None:

            app.compositor._thread.join()  # noqa: SLF001 — main blocks on compositor thread

    except KeyboardInterrupt:

        if not shutting_down:

            logger.info("Keyboard interrupt, shutting down")

            app.stop()

    return 0



if __name__ == "__main__":

    raise SystemExit(main())

