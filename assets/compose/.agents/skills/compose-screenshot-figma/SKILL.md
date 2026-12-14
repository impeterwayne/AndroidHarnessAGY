---
name: compose-screenshot-figma
description: "Verify Jetpack Compose UI directly against Figma reference PNGs using Compose Preview Screenshot Testing (AGP Test Suites `@PreviewTest`, with legacy plugin fallback for AGP < 9.5). Renders previews on the JVM via Layoutlib with no device required, diffs rendered screenshots against `docs/<feature>/figma/ref-*.png`, drives a bounded visual fix loop, and locks passing golden baselines. Use on Compose projects whenever implementing or verifying Figma screens/components or setting up screenshot tests."
---

# Compose Screenshot Testing Against Figma

Verify Jetpack Compose screens and components against Figma designs **without needing a physical device or emulator**. Compose Preview Screenshot Testing renders `@PreviewTest` composables on the JVM via Layoutlib; this skill pairs that renderer with Figma reference PNGs (`docs/<feature>/figma/ref-*.png`) to catch layout, spacing, color, typography, and icon deltas in seconds, then locks approved renders as golden regression tests.

Prefer **AGP Test Suites** (AGP `9.5.0-alpha03+`, engine `0.0.1-alpha16+`). Fall back to the legacy standalone plugin (`com.android.compose.screenshot`) only when the project is pinned to AGP `8.5–9.4`. See [references/agp-testsuites-dsl.md](./references/agp-testsuites-dsl.md) for exact Gradle DSL and task names.

---

## Workflow

1. **Detect or bootstrap** the module's screenshot test setup (AGP Test Suites vs legacy plugin).
2. **Write Figma-matched `@PreviewTest` functions** in `{module}/src/screenshotTest/kotlin/...` matching `docs/<feature>/figma-spec.md` §2 dimensions and §5 variant states.
3. **Render previews on JVM** through `gradle-run` (`update{SuiteName}{Target}{Variant}TestSuite`).
4. **Compare rendered PNGs against Figma PNGs** with `compare_figma_screenshot.py` and visually inspect `side-by-side.png` + `diff-heatmap.png`.
5. **Loop fixes (max 3 rounds)** — route real visual defects back to Stage 3 (Compose layout/tokens/strings) or Stage 2 (missing/wrong drawables/tokens), re-render, and re-compare.
6. **Lock baselines & run regression suite** — verify `test{SuiteName}{Target}{Variant}TestSuite` exits 0.

---

## Step 1: Detect or Bootstrap Screenshot Testing

Check the project before writing tests:

1. Read `gradle.properties` and `gradle/libs.versions.toml` (or root `build.gradle.kts`) to determine the AGP version.
2. Inspect the target module's `build.gradle.kts` for `screenshotTests.create(...)` (AGP Test Suites) or `com.android.compose.screenshot` (legacy plugin).
3. If neither is configured yet:
   - **AGP 9.5+ (recommended)**:
     - Add to root `gradle.properties`:
       ```properties
       android.experimental.enableScreenshotTest=true
       android.experimental.testSuiteSupport=true
       ```
     - Add to `{module}/build.gradle.kts`:
       ```kotlin
       android {
           testOptions {
               screenshotTests.create("screenshotTest") {
                   engineVersion = "0.0.1-alpha16"
                   targetVariants.add("debug") // or flavor+buildType, e.g. "demoDebug"
                   dependencies {
                       implementation(libs.androidx.compose.ui.tooling)
                       implementation("com.android.tools.screenshot:screenshot-validation-api:0.0.1-alpha16")
                   }
               }
           }
       }
       ```
   - **AGP 8.5–9.4 (legacy fallback)**: follow `testing-setup/references/android/studio/preview/compose-screenshot-testing.md`.
4. Discover the exact Gradle task names for the module (do not guess flavor names):
   ```sh
   python .agents/skills/gradle-run/scripts/gradle_run.py run \
     --workflow <id> --scope targeted \
     --question "What screenshot test tasks exist in :<module>?" -- \
     ./gradlew :<module>:tasks --group=verification
   ```
   Look for `update{SuiteName}{Target}{Variant}TestSuite` and `test{SuiteName}{Target}{Variant}TestSuite` (or legacy `update{Variant}ScreenshotTest` / `validate{Variant}ScreenshotTest`).

---

## Step 2: Author Figma-Matched `@PreviewTest` Functions

Place tests in `{module}/src/screenshotTest/kotlin/<package>/<Feature>ScreenshotTest.kt`.

Match `docs/<feature>/figma-spec.md` strictly:

- **Frame size (§2 `Size (dp)`)**: pass exact `widthDp` and `heightDp` to `@Preview`, plus `showBackground = true`. If Figma includes a fixed-height system status bar that your composable omits, either match the content height or pass `--crop-top-figma` in Step 4 — never silently distort aspect ratio.
- **Every §5 `Preview required` row**: emit one `@PreviewTest` function per row (`Default`, `Loading`, `Empty`, `Error`, `Dark`, `Disabled`, `Selected`). For `Dark`, set `uiMode = Configuration.UI_MODE_NIGHT_YES`.
- **Stateless only**: call the stateless `*Screen(uiState = ..., onEvent = {})` composable directly wrapped in `AppTheme`. Never construct a `ViewModel`, Hilt graph, or network client inside a preview test.
- **Realistic mock data**: match the exact sample text from §7 (`Dynamic` table) so text wrapping, line counts, and heights match the Figma frame.
- **Deterministic naming**: name functions `<Screen><State>ScreenshotTest` (e.g. `HomeDefaultScreenshotTest`, `HomeDarkScreenshotTest`, `HomeEmptyScreenshotTest`) so output PNGs in `reference/` map 1-to-1 to `docs/<feature>/figma/ref-<screen>[-<state>].png`.

Example:

```kotlin
package com.example.feature.home

import android.content.res.Configuration
import androidx.compose.runtime.Composable
import androidx.compose.ui.tooling.preview.Preview
import com.android.tools.screenshot.PreviewTest
import com.example.core.designsystem.theme.AppTheme

@PreviewTest
@Preview(widthDp = 360, heightDp = 800, showBackground = true)
@Composable
fun HomeDefaultScreenshotTest() {
    AppTheme {
        HomeScreen(
            uiState = homeSampleState(),
            onEvent = {},
        )
    }
}

@PreviewTest
@Preview(
    widthDp = 360,
    heightDp = 800,
    showBackground = true,
    uiMode = Configuration.UI_MODE_NIGHT_YES,
)
@Composable
fun HomeDarkScreenshotTest() {
    AppTheme(darkTheme = true) {
        HomeScreen(
            uiState = homeSampleState(),
            onEvent = {},
        )
    }
}
```

Note: `rule_gate.py` exempts `/src/screenshotTest*` source sets so sample strings and helper fixtures are never blocked.

---

## Step 3: Render Compose Screenshots via `gradle-run`

Always execute through `gradle-run` (never bare `./gradlew`, and never concurrently with another Gradle build in the same worktree):

```sh
python .agents/skills/gradle-run/scripts/gradle_run.py run \
  --workflow <id> --scope targeted \
  --question "Render Compose preview screenshots for :<module>" -- \
  ./gradlew :<module>:updateScreenshotTestDefaultDebugTestSuite
```

Rendered PNGs land in:
- **AGP Test Suites**: `{module}/src/{suiteName}{Target}{Variant}/reference/`
- **Legacy plugin**: `{module}/src/screenshotTest{Variant}/reference/`

Each file is named `<fqcn>.<methodName>_<previewHash>_0.png`.

---

## Step 4: Compare Rendered PNGs Against Figma Reference PNGs

For each screen/state pair that has a Figma reference image in `docs/<feature>/figma/ref-*.png`, run the bundled visual diff helper:

```sh
python .agents/skills/compose-screenshot-figma/scripts/compare_figma_screenshot.py \
  --figma docs/<feature>/figma/ref-home.png \
  --compose <module>/src/screenshotTestDefaultDebug/reference/*HomeDefaultScreenshotTest*.png \
  --out .agents/state/verify/figma-diff/home-default \
  --json
```

The script normalizes scale differences (e.g. Figma `scale: 2` vs Layoutlib density), checks aspect ratio, and writes three artifacts into `--out`:

- `metrics.json` — verdict (`MATCH`, `MINOR_DELTA`, `MISMATCH`), `ssim`, `mae`, `diff_pixel_pct`, `major_diff_pixel_pct`, `aspect_ratio_delta`, and top spatial `hotspots` (region + bounding box).
- `diff-heatmap.png` — dynamic intensity diff (subtle deltas in muted amber/blue, major layout/color deltas in bright magenta/red).
- `side-by-side.png` — 3-panel composite (`Figma Reference | Compose Render | Diff Heatmap`) for single-glance visual inspection.

### Interpreting Results (Never Trust Pixel Diff Blindly)

Inspect `side-by-side.png` (and `metrics.json`) directly using `view_file` alongside `docs/<feature>/figma-spec.md` and `docs/<feature>/figma-assets.json`:

**Accepted non-defects (do NOT loop on these):**
- Sub-pixel font rasterization and kerning differences between Figma (Skia/CoreText) and Android Layoutlib (FreeType) — typically small halo outlines on text in `diff-heatmap.png` with `ssim >= 0.90`.
- Snapped spacing/color/type values recorded in `docs/<feature>/figma-assets.json` → `tokens.snapped[]`.
- System status bar / navigation bar chrome present in the Figma frame when the composable renders inside `Scaffold` content (pass `--crop-top-figma <px>` to exclude it cleanly).
- Remote/network images rendered with Landscapist placeholders during host-side preview.

**Real visual defects (MUST fix and re-render):**
- Aspect ratio mismatch (`aspect_ratio_delta > 0.05`) caused by wrong `@Preview` dp size or broken `fillMaxSize`/scroll sizing.
- Missing, misplaced, clipped, or overlapping UI elements.
- Padding, margin, or spacing off by more than `2dp` relative to §4 (not covered by `tokens.snapped[]`).
- Wrong background, surface, text, or border color token (e.g. light-mode surface leaking into `Dark` preview).
- Wrong typography weight/size/line-height or missing `maxLines`/`TextOverflow.Ellipsis`.
- Missing, wrong-size, or wrongly tinted `ic_*` vector drawable.
- Wrong corner radius, elevation, or divider placement.

---

## Step 5: Bounded Visual Fix Loop (Max 3 Rounds)

When real visual defects exist:

1. Classify each defect by owner:
   - Layout, spacing, alignment, typography, colors, text, or preview setup → **Stage 3** (`figma-compose-developer`).
   - Missing/misaligned vector drawable (`viewportWidth`/`viewportHeight`, baked fill color) or missing theme token → **Stage 2** (`figma-asset-extractor`).
   - Element missing from §4/§5 because the spec missed it → **Stage 1** (`figma-analyzer`).
2. Fix ONLY the concrete measured defects (quote region, hotspot, expected spec value, and `side-by-side.png` path).
3. Re-run Step 3 (render) and Step 4 (compare).
4. **Hard 3-strike ceiling**: after 3 visual-fix rounds, stop looping and report remaining deltas with exact `side-by-side.png` paths and metrics in `<design>` so the human decides.

---

## Step 6: Lock Golden Baselines & Verify Regression Suite

Once every screen/state reaches visual parity (or accepted `tokens.snapped[]` tolerance):

1. Keep the approved PNGs in `{module}/src/{suiteName}{Target}{Variant}/reference/` as the Compose golden baselines.
2. Run the verification task through `gradle-run` to prove the screenshot suite itself passes cleanly:
   ```sh
   python .agents/skills/gradle-run/scripts/gradle_run.py run \
     --workflow <id> --scope targeted \
     --question "Do Compose screenshot tests pass against approved baselines?" -- \
     ./gradlew :<module>:testScreenshotTestDefaultDebugTestSuite
   ```
3. On failure, inspect `{module}/build/reports/tests/{taskName}/index.html`.
4. Record the task name, exit code, reference paths, and `side-by-side.png` paths in the verification report.
