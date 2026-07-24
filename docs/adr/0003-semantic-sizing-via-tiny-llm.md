# ADR 0003: Semantic Sizing via Tiny LLM

Object display size is inferred at runtime by TinyLlama (CPU, single-token output) when the user does not specify a size in voice. We rejected fixed pixel sizes and manual lookup tables because they cannot scale to an open vocabulary of summonable objects. CPU inference avoids GPU contention with Stable Diffusion and Whisper.
