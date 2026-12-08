#!/usr/bin/env bash
# Builds the compiled-language runner image (Java 21, C/C++ with gcc/g++, C# .NET 8, Go) inside a Vercel Sandbox.
# Run as root in a fresh sandbox (default universal image), then snapshot the sandbox with no expiration and set
# TOOLCHAIN_SNAPSHOT_ID (and TOOLCHAIN_REGION) on the API project. Paths must match services/api/forgeiq/runner.py.
set -euo pipefail
GO_VERSION=1.22.12
JDK_URL="https://api.adoptium.net/v3/binary/latest/21/ga/linux/x64/jdk/hotspot/normal/eclipse"
ORGJSON_URL="https://repo1.maven.org/maven2/org/json/json/20240303/json-20240303.jar"
NLOHMANN_URL="https://github.com/nlohmann/json/releases/download/v3.11.3/json.hpp"
CJSON_BASE="https://raw.githubusercontent.com/DaveGamble/cJSON/v1.7.18"

echo "== system compilers"
if command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq >/dev/null && apt-get install -y -qq gcc g++ make tar gzip ca-certificates >/dev/null
else
  dnf install -y -q gcc gcc-c++ tar gzip findutils util-linux libicu >/dev/null
fi
gcc --version | head -1; g++ --version | head -1

mkdir -p /opt/fq/java /opt/fq/include/nlohmann /opt/fq/cjson /opt/fq/cs /opt/fq/dotnethome /opt/fq/gocache /opt/fq/gopath /opt/fq/zigcache

echo "== Java 21"
mkdir -p /opt/jdk
curl -fsSL "$JDK_URL" | tar -xz -C /opt/jdk --strip-components=1
/opt/jdk/bin/java -version 2>&1 | head -1
curl -fsSL -o /opt/fq/java/json.jar "$ORGJSON_URL"
/opt/jdk/bin/java -Xshare:dump >/dev/null 2>&1 || true

echo "== C / C++ JSON libraries"
curl -fsSL -o /opt/fq/include/nlohmann/json.hpp "$NLOHMANN_URL"
curl -fsSL -o /opt/fq/cjson/cJSON.h "$CJSON_BASE/cJSON.h"
curl -fsSL -o /opt/fq/cjson/cJSON.c "$CJSON_BASE/cJSON.c"
gcc -O2 -std=c17 -c /opt/fq/cjson/cJSON.c -o /opt/fq/cjson/cJSON.o
# compile nlohmann once so the header is known good
printf '#include <nlohmann/json.hpp>\nint main(){return nlohmann::json::parse("{\\"a\\":1}")["a"].get<int>()-1;}\n' > /tmp/t.cpp
g++ -O2 -std=c++17 -I/opt/fq/include /tmp/t.cpp -o /tmp/t && /tmp/t

echo "== .NET 8"
curl -fsSL -o /tmp/dotnet-install.sh https://dot.net/v1/dotnet-install.sh
bash /tmp/dotnet-install.sh --channel 8.0 --install-dir /opt/dotnet >/dev/null
export DOTNET_CLI_HOME=/opt/fq/dotnethome DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1 DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1
/opt/dotnet/dotnet --version
mkdir -p /opt/fq/cs/app
cat > /opt/fq/cs/app/app.csproj <<'EOF'
<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <OutputType>Exe</OutputType>
    <TargetFramework>net8.0</TargetFramework>
    <Nullable>enable</Nullable>
    <ImplicitUsings>enable</ImplicitUsings>
    <AssemblyName>app</AssemblyName>
    <InvariantGlobalization>true</InvariantGlobalization>
    <TreatWarningsAsErrors>false</TreatWarningsAsErrors>
    <NoWarn>$(NoWarn);CS8600;CS8601;CS8602;CS8603;CS8604;CS8618;CS8625</NoWarn>
  </PropertyGroup>
</Project>
EOF
cat > /opt/fq/cs/app/Program.cs <<'EOF'
public static class Solution { public static System.Text.Json.Nodes.JsonNode? Solve(System.Text.Json.Nodes.JsonNode p) => p; }
public static class HexaIqEntry { public static void Main() { System.Console.Write(Solution.Solve(System.Text.Json.Nodes.JsonNode.Parse("{}")!)!.ToJsonString()); } }
EOF
(cd /opt/fq/cs/app && /opt/dotnet/dotnet restore -nologo -v q && /opt/dotnet/dotnet build -c Release -o out --no-restore -nologo -v q -p:UseAppHost=false && /opt/dotnet/dotnet out/app.dll && echo)

echo "== Go"
curl -fsSL "https://go.dev/dl/go${GO_VERSION}.linux-amd64.tar.gz" | tar -xz -C /opt
/opt/go/bin/go version
mkdir -p /tmp/gowarm && cd /tmp/gowarm
printf 'module sol\n\ngo 1.21\n' > go.mod
printf 'package main\nimport ("encoding/json";"io";"os";"fmt";"sort";"strings";"strconv";"math")\nfunc main(){b,_:=io.ReadAll(os.Stdin);var p map[string]any;json.Unmarshal(b,&p);x:=[]int{2,1};sort.Ints(x);fmt.Print(strings.Repeat("",0),strconv.Itoa(x[0]),math.Abs(-1))}\n' > main.go
GOCACHE=/opt/fq/gocache GOPATH=/opt/fq/gopath GOTOOLCHAIN=local /opt/go/bin/go build -o main . && echo '{}' | ./main && echo
cd / && rm -rf /tmp/gowarm /tmp/t /tmp/t.cpp

chmod -R a+rwX /opt/fq
chmod -R a+rX /opt/jdk /opt/dotnet /opt/go
echo "== toolchain ready"
