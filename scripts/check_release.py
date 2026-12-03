"""Check tracked release files without printing potential credentials."""
import re
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
files = subprocess.check_output(['git', '-c', f'safe.directory={root.as_posix()}', 'ls-files', '-z'], cwd=root).decode().split('\0')
problems = []
for name in filter(None, files):
    path = root / name
    if name.startswith(('data/', 'node_modules/', '.venv/')) or path.name.startswith(".ai-editor-config-") or (path.name.startswith('.env') and path.name != '.env.example'):
        problems.append((name, 'private runtime file'))
    content = path.read_text(encoding='utf-8', errors='replace')
    if re.search(r'(?i)\bker' + r'nel\b|KER' + r'NEL_', content):
        problems.append((name, 'unrelated project reference'))
    if re.search(r'\bsk-[A-Za-z0-9_-]{20,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----', content):
        problems.append((name, 'possible credential'))
    for line in content.splitlines():
        if re.match(r'^\s*AI_EDITOR_API_KEY\s*=\s*\S+', line):
            problems.append((name, 'nonempty API key assignment'))
if problems:
    for name, reason in problems:
        print(f'FAIL: {name}: {reason}')
    raise SystemExit(1)
print(f'Release check passed: {len(list(filter(None, files)))} tracked files; no detected credentials or unrelated branding.')
