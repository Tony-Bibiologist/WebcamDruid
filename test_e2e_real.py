"""E2E test: full app pipeline with real GPU models and time budgets.

Expected timings on RTX 3060 (12GB):
  - First startup (downloading models):  ~2-3 minutes
  - Subsequent startup (cached):          ~30-45 seconds
  - Fresh image generation:               ~4-6 seconds
  - Cached image:                         instant
"""
import sys
import time

sys.path.insert(0, ".")

STARTUP_BUDGET_S = 180  # includes model loading from disk
GENERATION_BUDGET_S = 15  # diffusion (1s) + background removal (3s) + margin


def wait_for_object(app, name: str, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = app.get_status()
        for obj in status["active_objects"]:
            if obj["name"] == name:
                return True
        time.sleep(0.3)
    return False


def main():
    from main import WebcamDruidApp

    print("=" * 60)
    print("  E2E TEST: Full WebcamDruid Pipeline (RTX 3060)")
    print("=" * 60)

    app = WebcamDruidApp()

    # --- TEST 1: Startup ---
    print(f"\n[TEST 1] App startup (budget: {STARTUP_BUDGET_S}s)")
    t0 = time.time()
    app.start(config_overrides={
        "output.mode": "overlay",
        "sizing.method": "fixed",
    })
    startup_time = time.time() - t0
    print(f"  Result: {startup_time:.1f}s")
    assert startup_time < STARTUP_BUDGET_S, f"FAIL: Startup took {startup_time:.1f}s"
    print("  PASS")

    # --- TEST 2: Fresh generation ---
    print(f"\n[TEST 2] Fresh generation 'unicorn' (budget: {GENERATION_BUDGET_S}s)")
    t1 = time.time()
    app._on_transcription("summon a unicorn center")
    found = wait_for_object(app, "unicorn", GENERATION_BUDGET_S)
    gen_time = time.time() - t1
    print(f"  Result: {gen_time:.1f}s")
    assert found, f"FAIL: 'unicorn' never appeared (waited {gen_time:.1f}s)"
    assert gen_time < GENERATION_BUDGET_S, f"FAIL: Took {gen_time:.1f}s"
    print("  PASS")

    # --- TEST 3: Second generation (same session) ---
    print(f"\n[TEST 3] Second generation 'dragon' (budget: {GENERATION_BUDGET_S}s)")
    t2 = time.time()
    app._on_transcription("summon a dragon top-left")
    found = wait_for_object(app, "dragon", GENERATION_BUDGET_S)
    gen2_time = time.time() - t2
    print(f"  Result: {gen2_time:.1f}s")
    assert found, f"FAIL: 'dragon' never appeared (waited {gen2_time:.1f}s)"
    assert gen2_time < GENERATION_BUDGET_S, f"FAIL: Took {gen2_time:.1f}s"
    print("  PASS")

    # --- TEST 4: Cache hit ---
    print("\n[TEST 4] Cache hit (budget: 2s)")
    app._on_transcription("clear all")
    time.sleep(0.5)
    t3 = time.time()
    app._on_transcription("summon a unicorn right")
    found = wait_for_object(app, "unicorn", 2.0)
    cache_time = time.time() - t3
    print(f"  Result: {cache_time:.1f}s")
    assert found, "FAIL: cached 'unicorn' didn't appear"
    print("  PASS")

    # --- TEST 5: Clear ---
    print("\n[TEST 5] Clear all")
    app._on_transcription("clear all")
    time.sleep(0.5)
    status = app.get_status()
    assert len(status["active_objects"]) == 0, "FAIL: Scene not cleared"
    print("  PASS")

    # --- TEST 6: Fuzzy/garbled input ---
    print(f"\n[TEST 6] Fuzzy input 'seven, a castle' (budget: {GENERATION_BUDGET_S}s)")
    t4 = time.time()
    app._on_transcription("seven, a castle bottom-right")
    found = wait_for_object(app, "castle", GENERATION_BUDGET_S)
    fuzzy_time = time.time() - t4
    print(f"  Result: {fuzzy_time:.1f}s")
    assert found, f"FAIL: 'castle' didn't appear from fuzzy input"
    print("  PASS")

    # --- Done ---
    app.stop()
    print("\n" + "=" * 60)
    print("  ALL 6 TESTS PASSED")
    print(f"  Startup: {startup_time:.1f}s")
    print(f"  Fresh gen: {gen_time:.1f}s | 2nd gen: {gen2_time:.1f}s | Cache: {cache_time:.1f}s")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
