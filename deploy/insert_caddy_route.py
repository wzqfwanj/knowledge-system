import sys

PATH = "/etc/caddy/Caddyfile"
SNIPPET = "/tmp/know.snippet"
FALLBACK = "reverse_proxy localhost:5000"

text = open(PATH, encoding="utf-8").read()
if "handle_path /know/*" in text:
    print("already inserted, nothing to do")
    sys.exit(0)

lines = text.splitlines()
indexes = [i for i, line in enumerate(lines) if line.strip() == FALLBACK]
if len(indexes) != 1:
    print("unexpected fallback line count:", indexes)
    sys.exit(1)

snippet = open(SNIPPET, encoding="utf-8").read().rstrip("\n").splitlines()
lines[indexes[0]:indexes[0]] = [""] + snippet + [""]
open(PATH, "w", encoding="utf-8").write("\n".join(lines) + "\n")
print("inserted before fallback, line", indexes[0] + 1)
