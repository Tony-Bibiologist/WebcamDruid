# ADR 0005: Push-to-Talk Primary, Wake Word Secondary

Push-to-talk is the primary voice input because it avoids false triggers from game audio, stream playback, and co-host speech. Wake word detection remains available as a secondary mode with a configurable confidence threshold. Streamers who need hands-free activation can enable wake word without making it the default interaction model.
