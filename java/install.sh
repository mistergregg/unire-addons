#!/bin/sh
# Java add-on. Runs as root while the image is built; this folder is at
# /opt/unire-addons/java. Which JDKs and build tools to install come from the
# add-on's settings, as UNIRE_JDKS and UNIRE_TOOLS ("a,!b,c": b is switched off).
set -eu
here=/opt/unire-addons/java
jdks=${UNIRE_JDKS:-jdk21}
tools=${UNIRE_TOOLS:-maven,gradle}
jdtls=${UNIRE_JDTLS:-true}
MAVEN_VERSION=3.9.9
GRADLE_VERSION=8.12.1

# on <list> <id>: is <id> switched on in an "a,!b,c" list?
on() { echo ",$1," | grep -q ",$2,"; }

case "$(uname -m)" in
  x86_64) arch=x64 ;;
  aarch64|arm64) arch=aarch64 ;;
  *) echo "unsupported architecture $(uname -m)" >&2; exit 1 ;;
esac

apt-get update
apt-get install -y --no-install-recommends ca-certificates curl unzip git
rm -rf /var/lib/apt/lists/*

mkdir -p /opt/jdk
for id in jdk8 jdk11 jdk17 jdk21 jdk25; do
  on "$jdks" "$id" || continue
  n=${id#jdk}
  echo "installing Temurin $n"
  curl -fsSL "https://api.adoptium.net/v3/binary/latest/$n/ga/linux/$arch/jdk/hotspot/normal/eclipse" -o /tmp/jdk.tgz
  mkdir -p "/opt/jdk/$id"
  tar -xzf /tmp/jdk.tgz -C "/opt/jdk/$id" --strip-components=1
  rm -f /tmp/jdk.tgz
  test -x "/opt/jdk/$id/bin/java"
done
ls /opt/jdk/*/bin/java >/dev/null 2>&1 || { echo "no JDK was installed: switch at least one on" >&2; exit 1; }

if on "$tools" maven; then
  curl -fsSL "https://archive.apache.org/dist/maven/maven-3/$MAVEN_VERSION/binaries/apache-maven-$MAVEN_VERSION-bin.tar.gz" -o /tmp/m.tgz
  curl -fsSL "https://archive.apache.org/dist/maven/maven-3/$MAVEN_VERSION/binaries/apache-maven-$MAVEN_VERSION-bin.tar.gz.sha512" -o /tmp/m.sha
  echo "$(cut -d' ' -f1 /tmp/m.sha)  /tmp/m.tgz" | sha512sum -c -
  mkdir -p /opt/maven && tar -xzf /tmp/m.tgz -C /opt/maven --strip-components=1
  ln -sf /opt/maven/bin/mvn /usr/local/bin/mvn
  rm -f /tmp/m.tgz /tmp/m.sha
fi
if on "$tools" gradle; then
  curl -fsSL "https://services.gradle.org/distributions/gradle-$GRADLE_VERSION-bin.zip" -o /tmp/g.zip
  curl -fsSL "https://services.gradle.org/distributions/gradle-$GRADLE_VERSION-bin.zip.sha256" -o /tmp/g.sha
  echo "$(cut -d' ' -f1 /tmp/g.sha)  /tmp/g.zip" | sha256sum -c -
  unzip -q /tmp/g.zip -d /opt && mv "/opt/gradle-$GRADLE_VERSION" /opt/gradle
  ln -sf /opt/gradle/bin/gradle /usr/local/bin/gradle
  rm -f /tmp/g.zip /tmp/g.sha
fi

# The language server (unire-lsp uses it for .java files). It runs on Java 17 or newer.
if [ "$jdtls" = true ]; then
  have17=false
  for v in 17 21 25; do if [ -x "/opt/jdk/jdk$v/bin/java" ]; then have17=true; fi; done
  if $have17; then
    mkdir -p /opt/jdtls
    curl -fsSL "https://download.eclipse.org/jdtls/snapshots/jdt-language-server-latest.tar.gz" -o /tmp/jdtls.tgz
    tar -xzf /tmp/jdtls.tgz -C /opt/jdtls
    rm -f /tmp/jdtls.tgz
    ls /opt/jdtls/plugins/org.eclipse.equinox.launcher_*.jar >/dev/null
    ln -sf "$here/bin/jdtls" /usr/local/bin/jdtls
  else
    echo "jdtls skipped: it needs Java 17, 21 or 25 to be installed" >&2
  fi
fi

# java, javac and the rest run from $JAVA_HOME, so the default JDK is a setting
# that needs no rebuild (the sandbox gets JAVA_HOME from Unire).
chmod 755 "$here"/bin/*
for t in java javac jar javadoc jshell jlink jcmd keytool; do ln -sf "$here/bin/jdk-tool" "/usr/local/bin/$t"; done
ln -sf "$here/bin/unire-java" /usr/local/bin/unire-java
chown -R node:node /opt/jdk /opt/maven /opt/gradle /opt/jdtls 2>/dev/null || true
