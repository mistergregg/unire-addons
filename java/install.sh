#!/bin/sh
# Java add-on. Runs as root while the image is built; this folder is at
# /opt/unire-addons/java. Which JDKs and build tools to install come from the
# add-on's settings, as UNIRE_JDKS and UNIRE_TOOLS ("a,!b,c": b is switched off).
set -eu
here=/opt/unire-addons/java
jdks=${UNIRE_JDKS:-jdk21}
tools=${UNIRE_TOOLS:-maven,gradle}
jdtls=${UNIRE_JDTLS:-true}
quality=${UNIRE_QUALITY:-}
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

# Code quality tools (each only if switched on). Versions are pinned and checked.
# They run on the newest JDK of 17 or more (see bin/lib-jdk17.sh).
fetch() { # fetch <url> <sha256> <file>
  curl -fsSL "$1" -o "$3"
  echo "$2  $3" | sha256sum -c -
}
if [ -n "$(echo "$quality" | tr ',' '\n' | grep -v '^!' | grep .)" ]; then
  have17=false
  for v in 17 21 25; do if [ -x "/opt/jdk/jdk$v/bin/java" ]; then have17=true; fi; done
  $have17 || { echo "the quality tools need Java 17, 21 or 25 to be installed" >&2; exit 1; }
  mkdir -p /opt/quality
  if on "$quality" google-java-format; then
    fetch "https://github.com/google/google-java-format/releases/download/v1.25.2/google-java-format-1.25.2-all-deps.jar" \
      25157797a0a972c2290b5bc71530c4f7ad646458025e3484412a6e5a9b8c9aa6 /opt/quality/google-java-format.jar
    ln -sf "$here/bin/google-java-format" /usr/local/bin/google-java-format
  fi
  if on "$quality" checkstyle; then
    fetch "https://github.com/checkstyle/checkstyle/releases/download/checkstyle-10.21.1/checkstyle-10.21.1-all.jar" \
      bbcdb8f2a30c1d10715a4ed5a45ae2a5d2d049b7002f70292ed0906ba4f2309e /opt/quality/checkstyle.jar
    ln -sf "$here/bin/checkstyle" /usr/local/bin/checkstyle
  fi
  if on "$quality" pmd; then
    fetch "https://github.com/pmd/pmd/releases/download/pmd_releases%2F7.9.0/pmd-dist-7.9.0-bin.zip" \
      dcb363fe20c2cc6faa700f3bf49034ef29b9a18f8892530d425a3f3b15eeea0d /tmp/pmd.zip
    unzip -q /tmp/pmd.zip -d /opt/quality && mv /opt/quality/pmd-bin-7.9.0 /opt/quality/pmd && rm -f /tmp/pmd.zip
    ln -sf "$here/bin/pmd" /usr/local/bin/pmd
  fi
  if on "$quality" spotbugs; then
    fetch "https://repo1.maven.org/maven2/com/github/spotbugs/spotbugs/4.9.0/spotbugs-4.9.0.zip" \
      47a8fcafb93da34dcaa8ab862c24dfd16263b9d0feb89fc68bdf75445ac0fe25 /tmp/sb.zip
    unzip -q /tmp/sb.zip -d /opt/quality && mv /opt/quality/spotbugs-4.9.0 /opt/quality/spotbugs && rm -f /tmp/sb.zip
    ln -sf "$here/bin/spotbugs" /usr/local/bin/spotbugs
  fi
fi

# The language server (unire-lsp uses it for .java files). Pinned: the newest snapshot moves to
# Java 25 without notice, and 1.60.0 is the last release that runs on Java 21. It needs Java 21
# or newer to be installed (bin/jdtls picks the newest).
if [ "$jdtls" = true ]; then
  have21=false
  for v in 21 25; do if [ -x "/opt/jdk/jdk$v/bin/java" ]; then have21=true; fi; done
  if $have21; then
    mkdir -p /opt/jdtls
    fetch "https://download.eclipse.org/jdtls/milestones/1.60.0/jdt-language-server-1.60.0-202606262232.tar.gz" \
      e94c303d8198f977930803582738771fd18c52c5492878410bf222b1aa81ef1d /tmp/jdtls.tgz
    tar -xzf /tmp/jdtls.tgz -C /opt/jdtls
    rm -f /tmp/jdtls.tgz
    ls /opt/jdtls/plugins/org.eclipse.equinox.launcher_*.jar >/dev/null
    ln -sf "$here/bin/jdtls" /usr/local/bin/jdtls
  else
    echo "jdtls skipped: it needs Java 21 or 25 to be installed" >&2
  fi
fi

# java, javac and the rest run from $JAVA_HOME, so the default JDK is a setting
# that needs no rebuild (the sandbox gets JAVA_HOME from Unire).
chmod 755 "$here"/bin/*
for t in java javac jar javadoc jshell jlink jcmd keytool; do ln -sf "$here/bin/jdk-tool" "/usr/local/bin/$t"; done
ln -sf "$here/bin/unire-java" /usr/local/bin/unire-java
chown -R node:node /opt/jdk /opt/maven /opt/gradle /opt/jdtls /opt/quality 2>/dev/null || true
