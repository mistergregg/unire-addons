# Sourced by the quality tool wrappers: sets JAVA17 and JAVA_HOME to the JDK to run them on,
# the newest installed one of 17 or more (they need it; they still check code written for any
# Java version). Not a command.
JAVA17=""
for v in 25 21 17; do
  if [ -x "/opt/jdk/jdk$v/bin/java" ]; then JAVA17="/opt/jdk/jdk$v/bin/java"; JAVA_HOME="/opt/jdk/jdk$v"; break; fi
done
if [ -z "$JAVA17" ]; then
  echo "$(basename "$0"): it needs Java 17, 21 or 25 (switch one on in the Java add-on's settings)" >&2
  exit 1
fi
export JAVA_HOME
