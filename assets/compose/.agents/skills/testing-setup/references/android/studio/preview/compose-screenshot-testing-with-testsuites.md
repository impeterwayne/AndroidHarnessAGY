> [!WARNING]
> **Experimental:** Compose Preview Screenshot Testing with AGP test suites is in active development. APIs and DSL syntax are subject to change. Report feedback and issues through the [issue tracker](https://issuetracker.google.com/issues/new?component=192708&template=840533).

Starting with Android Gradle Plugin (AGP) `9.5.0-alpha03` and Compose Preview Screenshot Testing engine `0.0.1-alpha16`, screenshot testing is integrated directly into AGP's native **test suites** framework.

This approach replaces the legacy standalone plugin (`com.android.compose.screenshot`). Adopt AGP test suites whenever your project meets the AGP 9.5+ requirement:

- **Native Gradle task lifecycle:** Screenshot tests integrate directly into standard Gradle and AGP testing lifecycles, improving task isolation and execution reliability.
- **Multi-variant and custom suite support:** Define multiple distinct screenshot test suites (such as `screenshotTest`, `uiTests`, or `smokeTests`) within a single module and target specific build variants (such as `demoDebug` or `release`).
- **Enhanced build performance and isolation:** Uses built-in artifact transforms (such as Layoutlib runtime extraction) and isolated classloading, with full support for Gradle Configuration Caching and Project Isolation.

> [!NOTE]
> If the project uses AGP 8.5–9.4 and cannot upgrade to AGP 9.5+ yet, fall back to the legacy standalone plugin guide in [compose-screenshot-testing.md](./compose-screenshot-testing.md).

## Requirements

- Android Studio Rabbit 1 Canary 4 or higher.
- Android Gradle Plugin (AGP) version `9.5.0-alpha03` or higher.
- Compose Screenshot Engine version `0.0.1-alpha16` or higher.
- JDK version 17 or higher.
- Compose enabled for your project (recommended: Compose Compiler Gradle plugin).

## Setup and configuration

### 1. Enable experimental flags

In the project's root `gradle.properties` file, enable both screenshot testing and test suite support:

```properties
android.experimental.enableScreenshotTest=true
android.experimental.testSuiteSupport=true
```

For large suites, increase the host-side test JVM heap size as needed:

```properties
android.compose.screenshot.maxHeapSize=4g
```

### 2. Configure the test suite in `build.gradle.kts`

In the module's `build.gradle.kts`, define a screenshot test suite inside `android { testOptions { ... } }`:

```kotlin
android {
    testOptions {
        screenshotTests.create("screenshotTest") { // suiteName can be customized (e.g. "uiTests")
            engineVersion = "0.0.1-alpha16"
            targetVariants.add("demoDebug") // Add specific variants to test (e.g. "debug")

            dependencies {
                implementation(libs.androidx.compose.ui.tooling)
                implementation("com.android.tools.screenshot:screenshot-validation-api:0.0.1-alpha16")
            }
        }
    }
}
```

### 3. Create the test source set

Create a source set directory matching the suite name:

```text
{module}/src/{suiteName}/kotlin/
```

For example, for a suite named `screenshotTest`:

```text
feature/foryou/impl/src/screenshotTest/kotlin/com/example/app/ForYouScreenTest.kt
```

### 4. Define composable preview tests

Annotate composables with `@PreviewTest` and standard `@Preview` or multi-preview annotations:

```kotlin
package com.example.app

import androidx.compose.runtime.Composable
import androidx.compose.ui.tooling.preview.Preview
import com.android.tools.screenshot.PreviewTest
import com.example.app.ui.theme.AppTheme

@PreviewTest
@Preview(showBackground = true)
@Composable
fun ForYouScreenPreview() {
    AppTheme {
        ForYouScreen(isSyncing = false)
    }
}
```

## Run screenshot tests

AGP test suites generate dedicated Gradle tasks from the suite name, target, and build variant:

- Pattern: `{action}{SuiteName}{Target}{Variant}TestSuite` (where `{Target}` defaults to `Default`).
- Discover exact task names in a module with `./gradlew :<module>:tasks --group=verification`.

### 1. Generate or update reference images

Render composable previews on the JVM (Layoutlib — no device or emulator needed) and store golden baseline reference images:

- Linux / macOS:
  ```sh
  ./gradlew :<module>:update{SuiteName}{Target}{Variant}TestSuite
  # Example:
  ./gradlew :app:updateScreenshotTestDefaultDemoDebugTestSuite
  ```
- Windows:
  ```bat
  gradlew.bat :<module>:updateScreenshotTestDefaultDemoDebugTestSuite
  ```

Reference images are written to:

```text
{module}/src/{suiteName}{Target}{Variant}/reference/
```

### 2. Verify and run tests

Render fresh screenshots and compare them against the reference images:

- Linux / macOS:
  ```sh
  ./gradlew :<module>:test{SuiteName}{Target}{Variant}TestSuite
  # Example:
  ./gradlew :app:testScreenshotTestDefaultDemoDebugTestSuite
  ```
- Windows:
  ```bat
  gradlew.bat :<module>:testScreenshotTestDefaultDemoDebugTestSuite
  ```

## Inspect test reports

When differences are detected or tests fail, AGP generates an HTML test report at:

```text
{module}/build/reports/tests/{taskName}/index.html
```

For example:

```text
app/build/reports/tests/testScreenshotTestDefaultDemoDebugTestSuite/index.html
```

The report includes:

- **Header metadata card:** Test name, preview method, variant, suite, and status badge.
- **Error categorization:** Flags `Reference Image Missing`, `Image Size Mismatch`, or `Pixel Mismatch` with copyable stack traces.
- **Dynamic visual diff:** Highlights subtle modifications with lower intensity and major changes with high-contrast emphasis so nested changes are not swallowed.

## Migrate from the legacy standalone plugin

### Build configuration DSL comparison

Legacy standalone plugin (deprecated):

```kotlin
plugins {
    alias(libs.plugins.screenshot)
}

dependencies {
    screenshotTestImplementation(libs.androidx.compose.ui.tooling)
    screenshotTestImplementation("com.android.tools.screenshot:screenshot-validation-api:0.0.1-alpha16")
}
```

AGP test suites (recommended):

```kotlin
android {
    testOptions {
        screenshotTests.create("screenshotTest") {
            engineVersion = "0.0.1-alpha16"
            targetVariants.add("demoDebug")

            dependencies {
                implementation(libs.androidx.compose.ui.tooling)
                implementation("com.android.tools.screenshot:screenshot-validation-api:0.0.1-alpha16")
            }
        }
    }
}
```

### Tasks and paths mapping

| Concept | Legacy setup (deprecated) | AGP test suites (recommended) |
| :--- | :--- | :--- |
| Update task | `./gradlew updateDebugScreenshotTest` | `./gradlew update{SuiteName}{Target}{Variant}TestSuite` |
| Test task | `./gradlew validateDebugScreenshotTest` | `./gradlew test{SuiteName}{Target}{Variant}TestSuite` |
| Reference path | `src/screenshotTestDebug/reference` | `src/{suiteName}{Target}{Variant}/reference` |
| Report path | `build/reports/screenshotTest/debug/` | `build/reports/tests/{taskName}/` |
