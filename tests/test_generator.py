"""Unit tests for image generation module (mocked inference)."""

from __future__ import annotations

from concurrent.futures import Future
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
import yaml
from PIL import Image

from src.generator.pipeline import GeneratorConfig, ImageGenerator
from src.generator.postprocess import PostProcessor
from src.generator.styles import DEFAULT_STYLE, PROMPT_TEMPLATE, StyleManager
from src.parser.size_classifier import (
    DEFAULT_SIZE_MAP,
    SizeClassifier,
    SizeClassifierConfig,
)


@pytest.fixture
def presets_dir(tmp_path: Path) -> Path:
    sticker = {
        "name": "sticker",
        "prompt_prefix": "clean vector sticker of",
        "prompt_suffix": "bold outlines, flat colors, white border, centered composition",
        "negative_prompt": "background, scenery, multiple objects, text, watermark, blurry",
    }
    realistic = {
        "name": "realistic",
        "prompt_prefix": "photorealistic 3D render of",
        "prompt_suffix": "studio lighting, high detail, sharp focus",
        "negative_prompt": "background, scenery, multiple objects, text, watermark, blurry, cartoon",
    }
    (tmp_path / "sticker.yaml").write_text(yaml.dump(sticker), encoding="utf-8")
    (tmp_path / "realistic.yaml").write_text(yaml.dump(realistic), encoding="utf-8")
    return tmp_path


class TestStyleManager:
    def test_loads_presets_from_directory(self, presets_dir: Path) -> None:
        manager = StyleManager(presets_dir=presets_dir)
        assert set(manager.preset_names) == {"realistic", "sticker"}

    def test_loads_builtin_presets(self) -> None:
        manager = StyleManager()
        names = set(manager.preset_names)
        assert {"sticker", "realistic", "cartoon", "pixel"}.issubset(names)

    def test_get_prompt_builds_positive_and_negative(self, presets_dir: Path) -> None:
        manager = StyleManager(presets_dir=presets_dir)
        positive, negative = manager.get_prompt("dragon", "sticker")

        assert positive == PROMPT_TEMPLATE.format(
            style_prefix="clean vector sticker of",
            object_name="dragon",
            style_suffix="bold outlines, flat colors, white border, centered composition",
        )
        assert "background" in negative

    def test_falls_back_to_sticker_for_unknown_style(self, presets_dir: Path) -> None:
        manager = StyleManager(presets_dir=presets_dir)
        positive, _ = manager.get_prompt("cat", "nonexistent")
        assert positive.startswith("clean vector sticker of")


class TestSizeClassifier:
    def test_label_to_pixels_mapping(self) -> None:
        assert SizeClassifier.label_to_pixels("tiny") == 96
        assert SizeClassifier.label_to_pixels("small") == 160
        assert SizeClassifier.label_to_pixels("medium") == 256
        assert SizeClassifier.label_to_pixels("large") == 384
        assert SizeClassifier.label_to_pixels("huge") == 512

    def test_parse_label_extracts_valid_word(self) -> None:
        assert SizeClassifier._parse_label("medium") == "medium"
        assert SizeClassifier._parse_label("The size is large.") == "large"
        assert SizeClassifier._parse_label("unknown") is None

    def test_classify_uses_llm_response(self) -> None:
        mock_llm = MagicMock(return_value={"choices": [{"text": " small "}]})
        classifier = SizeClassifier(config=SizeClassifierConfig(), llm=mock_llm)

        assert classifier.classify("butterfly") == DEFAULT_SIZE_MAP["small"]
        mock_llm.assert_called_once()

    def test_classify_falls_back_to_medium_on_llm_failure(self) -> None:
        mock_llm = MagicMock(side_effect=RuntimeError("llm unavailable"))
        classifier = SizeClassifier(config=SizeClassifierConfig(), llm=mock_llm)

        assert classifier.classify("castle") == DEFAULT_SIZE_MAP["medium"]

    def test_classify_falls_back_on_unexpected_output(self) -> None:
        mock_llm = MagicMock(return_value={"choices": [{"text": "enormous"}]})
        classifier = SizeClassifier(config=SizeClassifierConfig(), llm=mock_llm)

        assert classifier.classify("dragon") == DEFAULT_SIZE_MAP["medium"]

    def test_custom_size_map(self) -> None:
        custom = {"tiny": 64, "small": 128, "medium": 200, "large": 300, "huge": 400}
        mock_llm = MagicMock(return_value={"choices": [{"text": "large"}]})
        classifier = SizeClassifier(
            config=SizeClassifierConfig(size_map=custom),
            llm=mock_llm,
        )
        assert classifier.classify("whale") == 300


class TestPostProcessor:
    def test_resize_to_target_scales_longest_side(self) -> None:
        image = Image.new("RGBA", (512, 256), (255, 0, 0, 255))
        resized = PostProcessor._resize_to_target(image, 256)
        assert resized.size == (256, 128)

    def test_process_removes_background_and_resizes(self) -> None:
        source = Image.new("RGB", (512, 512), (0, 128, 255))
        rgba = Image.new("RGBA", (512, 512), (0, 128, 255, 255))

        mock_rembg = MagicMock()
        mock_rembg.remove = MagicMock(return_value=rgba)
        mock_session = MagicMock()
        processor = PostProcessor()
        processor._session = mock_session

        with patch.dict("sys.modules", {"rembg": mock_rembg}):
            result = processor.process(source, target_size=256)

        mock_rembg.remove.assert_called_once()
        assert result.shape == (256, 256, 4)
        assert result.dtype == np.uint8
        assert result[:, :, 3].max() == 255


class TestImageGenerator:
    @pytest.fixture
    def mock_pipeline(self) -> MagicMock:
        pipe = MagicMock()
        generated = Image.new("RGB", (512, 512), (10, 20, 30))
        pipe.return_value = MagicMock(images=[generated])
        return pipe

    def test_generate_sync_uses_style_manager_and_pipeline(
        self,
        presets_dir: Path,
        mock_pipeline: MagicMock,
    ) -> None:
        styles = StyleManager(presets_dir=presets_dir)
        generator = ImageGenerator(
            config=GeneratorConfig(model="sdxl-turbo", steps_sdxl=4),
            style_manager=styles,
        )

        with patch.object(generator, "_ensure_pipeline", return_value=mock_pipeline):
            image = generator.generate_sync("cat", "sticker", size=256)

        assert image.size == (512, 512)
        mock_pipeline.assert_called_once()
        call_kwargs = mock_pipeline.call_args.kwargs
        assert "cat" in call_kwargs["prompt"]
        assert call_kwargs["num_inference_steps"] == 4
        assert call_kwargs["width"] == 512
        assert call_kwargs["height"] == 512

    def test_sd15_uses_lcm_step_limit(self, presets_dir: Path, mock_pipeline: MagicMock) -> None:
        styles = StyleManager(presets_dir=presets_dir)
        generator = ImageGenerator(
            config=GeneratorConfig(model="sd15", steps_sd15=25),
            style_manager=styles,
        )

        with patch.object(generator, "_ensure_pipeline", return_value=mock_pipeline):
            generator.generate_sync("dog", "realistic", size=160)

        assert mock_pipeline.call_args.kwargs["num_inference_steps"] == 20

    def test_submit_returns_future_with_result(
        self,
        presets_dir: Path,
        mock_pipeline: MagicMock,
    ) -> None:
        styles = StyleManager(presets_dir=presets_dir)
        generator = ImageGenerator(
            config=GeneratorConfig(model="sdxl-turbo"),
            style_manager=styles,
        )

        with patch.object(generator, "_ensure_pipeline", return_value=mock_pipeline):
            future = generator.submit("bird", DEFAULT_STYLE, size=256)
            assert isinstance(future, Future)
            result = future.result(timeout=5.0)

        assert result.size == (512, 512)
        generator.shutdown()

    def test_load_pipeline_sd15(self) -> None:
        generator = ImageGenerator(config=GeneratorConfig(model="sd15"))
        mock_pipe = MagicMock()
        mock_pipe.to.return_value = mock_pipe
        mock_sd = MagicMock()
        mock_sd.from_pretrained.return_value = mock_pipe
        mock_lcm = MagicMock()
        mock_lcm.from_config.return_value = "lcm-scheduler"

        with patch.dict(
            "sys.modules",
            {
                "torch": MagicMock(cuda=MagicMock(is_available=lambda: False), float16="float16"),
                "diffusers": MagicMock(
                    StableDiffusionPipeline=mock_sd,
                    LCMScheduler=mock_lcm,
                ),
            },
        ):
            pipe = generator._load_pipeline("sd15")

        mock_sd.from_pretrained.assert_called_once()
        mock_pipe.load_lora_weights.assert_called_once()
        assert pipe is mock_pipe

    def test_load_pipeline_sdxl_turbo(self) -> None:
        generator = ImageGenerator(config=GeneratorConfig(model="sdxl-turbo"))
        mock_pipe = MagicMock()
        mock_pipe.to.return_value = mock_pipe
        mock_sdxl = MagicMock()
        mock_sdxl.from_pretrained.return_value = mock_pipe

        with patch.dict(
            "sys.modules",
            {
                "torch": MagicMock(cuda=MagicMock(is_available=lambda: False), float16="float16"),
                "diffusers": MagicMock(StableDiffusionXLPipeline=mock_sdxl),
            },
        ):
            pipe = generator._load_pipeline("sdxl-turbo")

        mock_sdxl.from_pretrained.assert_called_once()
        assert pipe is mock_pipe
