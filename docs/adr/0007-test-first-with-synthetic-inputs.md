# ADR 0007: Test-First with Synthetic Inputs

End-to-end tests use pre-recorded video and audio fixtures instead of real webcam and microphone hardware. The golden test ("summon a cat center") must pass in CI without peripherals. Automated tests may mock the virtual camera layer while still asserting compositor state and frame pipeline behavior.
