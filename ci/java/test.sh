#!/bin/sh
# Checks the Java add-on inside an image that has it (the default settings: Java 21, Maven and Gradle). Run from the root of this repo.
set -e
d=$(mktemp -d)
test -x "$JAVA_HOME/bin/java" || export JAVA_HOME=/opt/jdk/jdk21
java -version 2>&1 | grep -q 'build 21' || { echo "java is not Java 21"; exit 1; }
unire-java list | grep -q jdk21
mkdir -p "$d/src"
cat > "$d/src/Hello.java" <<'JAVA'
public class Hello { public static void main(String[] a) { System.out.println("hello " + System.getProperty("java.specification.version")); } }
JAVA
javac -d "$d/out" "$d/src/Hello.java"
test "$(java -cp "$d/out" Hello)" = "hello 21"
mvn -v | grep -q "Apache Maven"
gradle --version | grep -q Gradle
command -v jdtls >/dev/null
sh -n /opt/unire-addons/java/bin/jdtls
ls /opt/jdtls/plugins/org.eclipse.equinox.launcher_*.jar >/dev/null
echo "java add-on: all checks passed"
