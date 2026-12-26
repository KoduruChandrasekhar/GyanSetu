#!/usr/bin/env bash
# Runs every test in four independent groups at the same time, leaving half of a typical laptop free.
cd "$(dirname "$0")/.." || exit 1
out=$(mktemp -d); pids=()
run() { python -m pytest -q -p no:cacheprovider "$@" > "$out/${#pids[@]}" 2>&1 & pids+=($!); }
a="binary_search or second_largest or bubble or brackets or factorial"
b="fibonacci or gcd or palindrome or vowels or word_count"
run tests/test_engine.py -k "$a"
run tests/test_engine.py -k "($b) and not ($a)"
run tests/test_engine.py -k "not ($a) and not ($b)"
run tests/test_server.py
node tests/translations.mjs > "$out/lang" 2>&1 & pids+=($!)
bad=0; for p in "${pids[@]}"; do wait "$p" || bad=1; done
grep -hE "^(FAILED|ERROR|E  )|passed|failed|keys match|problems" "$out"/* | cut -c1-200
rm -r "$out"; exit $bad
