---
name: test-report
description: Show test results and code coverage to the owner in the chat's side panel, for any language, by running unire-report after the tests. Use after you run a project's tests (JUnit, pytest, Go, Jest, Maven, Gradle ...) or measure coverage, or when the owner asks how the tests or coverage look.
---

# Test and coverage report add-on

When to use: you ran (or are about to run) a project's tests, or the owner wants to see test results or coverage. The owner sees a panel beside the chat with passing and failing tests, the failure messages, per-file coverage with the uncovered lines, and what changed since the last run.

## How

1. Run the tests so that they write a report file (below), and coverage if the project measures it.
2. Run `unire-report` from the project folder (it searches there). It reads every report it finds, prints a short summary, and writes `/workspace/unire-report.json`, which the panel shows and refreshes. Run it again after each test run: the panel then shows the difference.
3. Read the summary it prints (failures are listed with their message) and carry on from there. For the full stack trace of a failure, look at the report file you ran from, not the panel.

`unire-report path/to/junit.xml other/dir` reads only what you name. It finds reports of these kinds by their content, wherever they are, but not in `.git`, `node_modules` or virtual environments:
- JUnit XML: tests of almost any language.
- Cobertura XML, JaCoCo XML, lcov (`lcov.info`): coverage.

## Getting the reports

- Maven: `mvn -q verify` (surefire writes `target/surefire-reports/TEST-*.xml`; with the JaCoCo plugin in the pom, `target/site/jacoco/jacoco.xml`). Gradle: `./gradlew test jacocoTestReport --console=plain` (`build/test-results/test/*.xml`, `build/reports/jacoco/test/jacocoTestReport.xml` when the XML report is on in the build file).
- Python: `pytest --junitxml=junit.xml --cov --cov-branch --cov-report=xml` (needs pytest-cov in the venv); or `coverage run -m pytest` then `coverage xml`.
- Go: `go test -coverprofile=cover.out ./...` and `gotestsum --junitfile junit.xml` (if gotestsum is installed). JavaScript: jest-junit (`--reporters=jest-junit`) and `--coverage --coverageReporters=lcov`. Other tools that write JUnit XML work the same.

## Limits

- It shows what the report files say. If a test run did not write a report, there is nothing to show: add the report option, do not edit the tests.
- Do not commit `unire-report.json` or the report files unless the project already does.
- Reports over 60 MB are skipped, and very large ones are cut (all failures are kept, most passing tests are listed by name only).
