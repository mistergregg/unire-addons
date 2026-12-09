---
name: java
description: Build, test and run Java projects in the sandbox with a JDK (Temurin 8, 11, 17, 21 or 25, whichever the owner installed), Maven and Gradle, using the owner's artifact repository if they set one. Use when the task involves Java or Kotlin/JVM code, a pom.xml, build.gradle, mvn, gradle, JUnit tests, or choosing a JDK version.
---

# Java add-on

When to use: the project is Java (or another JVM language) and you need to compile it, run its tests or check your change.

## What is set up

- `JAVA_HOME` is the owner's default JDK. `java`, `javac`, `jar` and the other JDK commands use it, and so do Maven and Gradle. Every installed JDK also has its own variable: `JAVA_HOME_17`, `JAVA_HOME_21` and so on (the variable exists for all versions; only the installed ones have a folder).
- `unire-java list` shows the installed JDKs and which one is in use. To use another one for a command: `JAVA_HOME=$JAVA_HOME_17 mvn -q test`, or for the shell: `eval "$(unire-java use 17)"`.
- A JDK that is not installed cannot be added from here. If the project needs one (check `unire-java list` against the project's `maven.compiler.release`, `sourceCompatibility` or `.java-version`), tell the owner to switch it on in Settings, Add-ons, Java, JDKs to install.
- `UNIRE_JAVA_BUILD_TOOL` is `maven` or `gradle`: what the owner prefers for a project that does not say. A project that has a `pom.xml` or `build.gradle(.kts)` uses its own tool, and its `./mvnw` or `./gradlew` wrapper when it has one (prefer the wrapper: it pins the version the project expects).
- `unire-lsp refs|def|symbols File.java:<line> <name>` finds uses, definitions and the symbols of a file with the jdtls language server, which is more reliable than grep for a rename or an impact check. The first call on a project waits while jdtls imports it (it can take minutes, and needs the dependencies to be downloadable); later calls are quicker. If it says `jdtls` cannot start, the owner turned it off or has no JDK 21+ installed.
- If the owner set an artifact repository, Maven (`~/.m2/settings.xml`) and Gradle (`~/.gradle/init.d/unire-mirror.gradle`) already use it for everything they download. Do not add other repositories or change those files. If a download fails with a connection or "not found" error, say so: the repository may need to be allowed in Unire's network settings, or may lack that artifact.

## Quality tools (only if the owner switched them on)

Check with `command -v checkstyle` etc.; if one is missing it is off, so use the project's own Maven/Gradle plugin instead, or say so.
- `google-java-format --replace File.java` formats; `google-java-format --set-exit-if-changed --dry-run File.java` only checks (exit 1 = would change). Do not reformat files you were not asked to touch.
- `checkstyle File.java|dir` uses Google's rules (`-c /sun_checks.xml` or `-c project-checkstyle.xml` for others). A project with its own Checkstyle config in the pom runs that with `mvn -q checkstyle:check`: prefer it.
- `pmd check -d src -R rulesets/java/quickstart.xml -f text` finds bug patterns and unused code.
- `spotbugs -textui target/classes` finds bugs in compiled code: compile first.
- They run on the newest JDK 17+ whatever `JAVA_HOME` is. Test coverage (JaCoCo) comes from the project's plugin: `mvn -q verify` or `./gradlew test jacocoTestReport`, then read `target/site/jacoco/jacoco.csv` or `build/reports/jacoco/`.

- Maven is told to download with its older "wagon" transport (`MAVEN_OPTS`), because the default one ignores the sandbox's proxy settings and then cannot reach any repository while network protection is on. Do not remove it.

## How to work

1. Look for `./mvnw`, `./gradlew`, `pom.xml`, `build.gradle` or `build.gradle.kts` to see which tool the project uses.
2. Compile and test with the project's own command, quietly first: `mvn -q test`, `./gradlew test --console=plain`. On a failure read the report (`target/surefire-reports/`, `build/reports/tests/`), not just the console tail.
3. Run one test class while you iterate: `mvn -q -Dtest=FooTest test`, `./gradlew test --tests FooTest`.
4. If the owner has the `test-report` add-on, run `unire-report` after the tests: it shows them the results and coverage in the side panel.
5. Before you finish, run the full build the project's CI runs (usually `mvn -q verify` or `./gradlew check`).

## Limits

- The first build of a project downloads its dependencies (slow). Maven's and Gradle's caches (`~/.m2`, `~/.gradle`) are in the home folder, which every chat shares, so later chats reuse them.
- If the repository needs a login, the owner saved it in Unire, not here: Maven and Gradle then talk to `http://unire-artifacts/java/`, which Unire answers by fetching from the real repository with the login. You never see the login. It only reads (GET, HEAD): you cannot publish to the repository from here. This works only while the chat has network protection on (not Full access).
