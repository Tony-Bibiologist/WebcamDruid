"""Stable Diffusion pipeline with async queue interface."""

from __future__ import annotations

import logging
import queue
import threading
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Any

from PIL import Image

from src.generator.styles import StyleManager

logger = logging.getLogger(__name__)

GENERATION_SIZE = 512

SD15_MODEL_ID = "runwayml/stable-diffusion-v1-5"
SD15_LCM_LORA_ID = "latent-consistency/lcm-lora-sdv1-5"
SDXL_TURBO_MODEL_ID = "stabilityai/sdxl-turbo"


@dataclass
class GeneratorConfig:
    model: str = "sdxl-turbo"
    default_style: str = "sticker"
    steps_sd15: int = 15
    steps_sdxl: int = 4
    auto_download: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GeneratorConfig:
        return cls(
            model=data.get("model", "sdxl-turbo"),
            default_style=data.get("default_style", "sticker"),
            steps_sd15=int(data.get("steps_sd15", 15)),
            steps_sdxl=int(data.get("steps_sdxl", 4)),
            auto_download=bool(data.get("auto_download", True)),
        )


class ImageGenerator:
    """SD 1.5 / SDXL Turbo generator running on a dedicated worker thread."""

    def __init__(
        self,
        config: GeneratorConfig | dict[str, Any] | None = None,
        style_manager: StyleManager | None = None,
        on_progress: Any | None = None,
    ) -> None:
        if isinstance(config, dict):
            self.config = GeneratorConfig.from_dict(config)
        else:
            self.config = config or GeneratorConfig()

        self.style_manager = style_manager or StyleManager()
        self._on_progress = on_progress
        self._pipe = None
        self._model_key: str | None = None
        self._lock = threading.Lock()
        self._request_queue: queue.Queue[tuple[str, str, int, Future]] = queue.Queue()
        self._worker = threading.Thread(target=self._worker_loop, name="ImageGenerator", daemon=True)
        self._worker.start()

    def _emit_progress(self, stage: str, text: str) -> None:
        print(f"  >> [{stage.upper()}] {text}")
        if self._on_progress:
            self._on_progress(stage, text)

    def warmup(self) -> None:
        """Pre-load the diffusion model so first generation is fast."""
        with self._lock:
            self._ensure_pipeline()

    @property
    def queue_length(self) -> int:
        return self._request_queue.qsize()

    def submit(self, object_name: str, style: str, size: int) -> Future[Image.Image]:
        future: Future[Image.Image] = Future()
        self._request_queue.put((object_name, style, size, future))
        return future

    def generate_sync(self, object_name: str, style: str, size: int) -> Image.Image:
        del size  # generation is always 512x512; size is used downstream by PostProcessor
        return self._generate(object_name, style)

    def shutdown(self) -> None:
        self._request_queue.put(None)
        self._worker.join(timeout=5.0)

    def _worker_loop(self) -> None:
        while True:
            item = self._request_queue.get()
            if item is None:
                break

            object_name, style, size, future = item
            try:
                result = self.generate_sync(object_name, style, size)
            except Exception as exc:
                logger.exception("Generation failed for '%s'", object_name)
                future.set_exception(exc)
            else:
                future.set_result(result)
            finally:
                self._request_queue.task_done()

    def _generate(self, object_name: str, style: str) -> Image.Image:
        style_name = style or self.config.default_style
        positive, negative = self.style_manager.get_prompt(object_name, style_name)
        steps = self._steps_for_model()

        with self._lock:
            pipe = self._ensure_pipeline()
            self._emit_progress("generating", f"Running diffusion for '{object_name}' ({steps} steps)...")
            logger.info(
                "Generating '%s' (style=%s, model=%s, steps=%d)",
                object_name,
                style_name,
                self.config.model,
                steps,
            )
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass

            guidance = 0.0 if not self._is_sd15() else 1.0
            output = pipe(
                prompt=positive,
                negative_prompt=negative if self._is_sd15() else None,
                num_inference_steps=steps,
                width=GENERATION_SIZE,
                height=GENERATION_SIZE,
                guidance_scale=guidance,
            )
            image = output.images[0]

            try:
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass

            self._emit_progress("post-processing", "Removing background...")
            return image

    def _steps_for_model(self) -> int:
        if self._is_sd15():
            return max(1, min(self.config.steps_sd15, 20))
        return max(1, min(self.config.steps_sdxl, 4))

    def _is_sd15(self) -> bool:
        return self.config.model in ("sd15", "sd-1.5", "stable-diffusion-1.5")

    def _ensure_pipeline(self):
        model_key = "sd15" if self._is_sd15() else "sdxl-turbo"
        if self._pipe is not None and self._model_key == model_key:
            return self._pipe

        self._emit_progress("loading", f"Loading {model_key} model (first time may take a minute)...")
        logger.info("Loading %s pipeline (float16, kept in VRAM)", model_key)
        self._pipe = self._load_pipeline(model_key)
        self._model_key = model_key
        self._emit_progress("model ready", f"{model_key} loaded on GPU")
        return self._pipe

    def _load_pipeline(self, model_key: str):
        import torch
        from diffusers import StableDiffusionPipeline, StableDiffusionXLPipeline

        if torch.cuda.is_available():
            torch.backends.cudnn.enabled = False

        try:
            from huggingface_hub.utils import enable_progress_bars

            enable_progress_bars()
        except ImportError:
            pass

        dtype = torch.float16
        device = "cuda" if torch.cuda.is_available() else "cpu"
        logger.info("Initializing %s pipeline on %s (float16)", model_key, device)

        if model_key == "sd15":
            logger.info("Downloading/loading SD 1.5 from HuggingFace: %s", SD15_MODEL_ID)
            pipe = StableDiffusionPipeline.from_pretrained(
                SD15_MODEL_ID,
                torch_dtype=dtype,
                safety_checker=None,
            )
            logger.info("Loading LCM-LoRA weights: %s", SD15_LCM_LORA_ID)
            pipe.load_lora_weights(SD15_LCM_LORA_ID)
            from diffusers import LCMScheduler

            pipe.scheduler = LCMScheduler.from_config(pipe.scheduler.config)
        else:
            logger.info("Downloading/loading SDXL Turbo from HuggingFace: %s", SDXL_TURBO_MODEL_ID)
            pipe = StableDiffusionXLPipeline.from_pretrained(
                SDXL_TURBO_MODEL_ID,
                torch_dtype=dtype,
                variant="fp16",
            )

        pipe = pipe.to(device)
        return pipe
