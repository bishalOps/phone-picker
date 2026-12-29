#!/bin/bash
# Builds the 26 iOSWorld apps for the iPhone Simulator, and WebDriverAgent, which reads and taps the
# screen. Both are other people's open source, so this runs in a job that holds no secrets.
#   ios/build.sh <iosworld checkout> <where to put the finished .app folders>
set -uo pipefail
WORLD=$(cd "$1" && pwd); mkdir -p "$2"; OUT=$(cd "$2" && pwd); LOGS="$OUT/logs"; mkdir -p "$LOGS"
good=0; bad=()
while IFS='|' read -r name path; do
  name=$(echo "$name" | xargs); path=$(echo "$path" | xargs)
  [[ -z "$name" || "$name" == \#* ]] && continue
  [[ -d "$OUT/$name.app" ]] && { good=$((good + 1)); continue; }     # kept from last time
  dir="$WORLD/iphone/bootstrap/$path"; start=$SECONDS
  what=$(find "$dir" -maxdepth 2 -name "*.xcworkspace" -not -path "*.xcodeproj/*" | head -1); kind=-workspace
  [[ -z "$what" ]] && { what=$(find "$dir" -maxdepth 2 -name "*.xcodeproj" | head -1); kind=-project; }
  schemes=$(xcodebuild -list $kind "$what" 2>/dev/null | awk '/Schemes:/{s=1;next} s&&NF{gsub(/^ +/,"");print}')
  scheme=$(echo "$schemes" | grep -ix "$name" || echo "$schemes" | grep -viE "test|widget|extension" | head -1)
  app=""
  for how in "" "SWIFT_COMPILATION_MODE=wholemodule"; do      # the second way is easier on the compiler
  rm -rf "$RUNNER_TEMP/dd/$name"
  xcodebuild $kind "$what" -scheme "$scheme" -configuration Debug -sdk iphonesimulator \
       -destination "generic/platform=iOS Simulator" -derivedDataPath "$RUNNER_TEMP/dd/$name" \
       ARCHS="$(uname -m)" ONLY_ACTIVE_ARCH=NO COMPILER_INDEX_STORE_ENABLE=NO $how build > "$LOGS/$name.log" 2>&1 \
    && app=$(find "$RUNNER_TEMP/dd/$name/Build/Products/Debug-iphonesimulator" -maxdepth 1 -name "*.app" | head -1)
  [[ -n "$app" ]] && break
  done
  if [[ -n "$app" ]]; then
    cp -R "$app" "$OUT/$name.app"; good=$((good + 1)); echo "ok    $name  $((SECONDS - start)) s  ($scheme)"
  else
    bad+=("$name"); echo "FAILED $name  ($scheme)"; grep -E "error:|fatal|crash|Killed|signal" "$LOGS/$name.log" | sort -u | head -8 | cut -c1-600
    grep -nE "SwiftCompile|Failed frontend|Stack dump|Command SwiftCompile failed|exit code|The following build commands" -A6 "$LOGS/$name.log" | cut -c1-300 | tail -40
  fi
  rm -rf "$RUNNER_TEMP/dd/$name"
done < "$WORLD/iphone/bootstrap/repos.txt"
echo "$good apps built, failed: ${bad[*]:-none}"

[[ -d "$OUT/wda.app" ]] && exit 0
cd "$RUNNER_TEMP" && npm pack --silent appium-webdriveragent@"${WDA_VERSION:-latest}" && mkdir -p wda && tar xzf appium-webdriveragent-*.tgz -C wda --strip-components 1
echo "WebDriverAgent $(python3 -c 'import json;print(json.load(open("wda/package.json"))["version"])')"
xcodebuild build-for-testing -project wda/WebDriverAgent.xcodeproj -scheme WebDriverAgentRunner -sdk iphonesimulator \
  -destination "generic/platform=iOS Simulator" -derivedDataPath "$RUNNER_TEMP/dd-wda" ARCHS="$(uname -m)" ONLY_ACTIVE_ARCH=NO \
  COMPILER_INDEX_STORE_ENABLE=NO > "$LOGS/wda.log" 2>&1 || { grep -E "error:" "$LOGS/wda.log" | head; exit 1; }
cp -R "$RUNNER_TEMP/dd-wda/Build/Products/Debug-iphonesimulator/WebDriverAgentRunner-Runner.app" "$OUT/wda.app"
du -sh "$OUT"; [[ $good -ge 20 ]]
