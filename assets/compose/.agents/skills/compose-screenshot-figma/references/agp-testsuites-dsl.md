# AGP Test Suites & Legacy Plugin Reference

Quick reference for configuring and running Compose Preview Screenshot Testing across AGP versions.

## 1. AGP 9.5+ Test Suites (Recommended)

Requirements: AGP `9.5.0-alpha03+`, Android Studio Rabbit 1 Canary 4+, Screenshot Engine `0.0.1-alpha16+`, JDK 17+, Compose Compiler Gradle plugin.

### `gradle.properties`

```properties
android.experimental.enableScreenshotTest=true
android.experimental.testSuiteSupport=true
android.compose.screenshot.maxHeapSize=4g
```

### Module `build.gradle.kts`

```kotlin
android {
    testOptions {
        screenshotTests.create("screenshotTest") {
            engineVersion = "0.0.1-alpha16"
            targetVariants.add("debug") // or product-flavor variant, e.g. "demoDebug"

            dependencies {
                implementation(libs.androidx.compose.ui.tooling)
                implementation("com.android.tools.screenshot:screenshot-validation-api:0.0.1-alpha16")
            }
        }
    }
}
```

### Task Naming & Paths

| Item | Pattern | Example (`suite=screenshotTest`, `variant=demoDebug`) |
| :--- | :--- | :--- |
| Source set | `{module}/src/{suiteName}/kotlin/` | `feature/home/src/screenshotTest/kotlin/` |
| Update / render task | `:{module}:update{SuiteName}{Target}{Variant}TestSuite` | `:feature:home:updateScreenshotTestDefaultDemoDebugTestSuite` |
| Validate / test task | `:{module}:test{SuiteName}{Target}{Variant}TestSuite` | `:feature:home:testScreenshotTestDefaultDemoDebugTestSuite` |
| Reference PNGs | `{module}/src/{suiteName}{Target}{Variant}/reference/` | `feature/home/src/screenshotTestDefaultDemoDebug/reference/` |
| HTML diff report | `{module}/build/reports/tests/{taskName}/index.html` | `feature/home/build/reports/tests/testScreenshotTestDefaultDemoDebugTestSuite/index.html` |

`{Target}` defaults to `Default`. If the module defines no product flavors and targets `"debug"`, the variant segment is `Debug` (e.g. `updateScreenshotTestDefaultDebugTestSuite`). Always confirm with `./gradlew :<module>:tasks --group=verification`.

---

## 2. AGP 8.5–9.4 Legacy Standalone Plugin (Fallback)

Use only when the project cannot yet upgrade to AGP 9.5+.

### `gradle.properties`

```properties
android.experimental.enableScreenshotTest=true
android.compose.screenshot.maxHeapSize=4g
```

### `gradle/libs.versions.toml` + Module `build.gradle.kts`

```kotlin
plugins {
    alias(libs.plugins.screenshot) // id = "com.android.compose.screenshot", version = "0.0.1-alpha15"
}

android {
    experimentalProperties["android.experimental.enableScreenshotTest"] = true
}

dependencies {
    screenshotTestImplementation(libs.androidx.compose.ui.tooling)
    screenshotTestImplementation("com.android.tools.screenshot:screenshot-validation-api:0.0.1-alpha15")
}
```

### Legacy Task Naming & Paths

| Item | Pattern | Example (`variant=debug`) |
| :--- | :--- | :--- |
| Source set | `{module}/src/screenshotTest/kotlin/` | `feature/home/src/screenshotTest/kotlin/` |
| Update / render task | `:{module}:update{Variant}ScreenshotTest` | `:feature:home:updateDebugScreenshotTest` |
| Validate / test task | `:{module}:validate{Variant}ScreenshotTest` | `:feature:home:validateDebugScreenshotTest` |
| Reference PNGs | `{module}/src/screenshotTest{Variant}/reference/` | `feature/home/src/screenshotTestDebug/reference/` |
| HTML diff report | `{module}/build/reports/screenshotTest/preview/{variant}/index.html` | `feature/home/build/reports/screenshotTest/preview/debug/index.html` |

---

## 3. `@Preview` Sizing Rules for Figma Frames

| Figma frame spec (§2 / §5) | `@Preview` parameters |
| :--- | :--- |
| Mobile screen `360x800` dp | `@Preview(widthDp = 360, heightDp = 800, showBackground = true)` |
| Tall scroll screen `360x1200` dp | `@Preview(widthDp = 360, heightDp = 1200, showBackground = true)` |
| Bottom sheet / card `360x320` dp | `@Preview(widthDp = 360, heightDp = 320, showBackground = true)` |
| Dark mode variant | Add `uiMode = Configuration.UI_MODE_NIGHT_YES` |
| Accessibility font scale | Add `fontScale = 1.5f` |
| Component-only frame | Match component widthDp/heightDp or wrap in `Surface(Modifier.padding(16.dp))` |

---

## 4. Common Layoutlib Pitfalls

- **Non-deterministic data**: Never read `System.currentTimeMillis()`, `LocalDate.now()`, or `Random` inside a `@PreviewTest`; pass fixed timestamps and IDs via `UiState`.
- **Network images**: Landscapist `GlideImage` cannot fetch remote URLs inside Layoutlib; provide a `previewPlaceholder` drawable matching the Figma aspect ratio so Layoutlib renders cleanly.
- **Animations**: Infinite transitions freeze on frame 0 in Layoutlib — pass explicit steady-state parameters (e.g. `isLoading = true` renders deterministic shimmer/skeleton bounds).
- **Custom fonts / resources**: Ensure fonts and drawables live in `res/` of the module or a dependency module so Layoutlib resolves them identically to runtime.
