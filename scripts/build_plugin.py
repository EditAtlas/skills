"""Build the EditAtlas plugin for Claude's directory: every skill in skills/ plus the EditAtlas MCP server, in one
folder that Claude installs as one plugin.

  python scripts/build_plugin.py --out ../mcp/plugin     # write the plugin folder (replaces what is there)
  python scripts/build_plugin.py --check                 # build into a temporary folder and check the rules only

The plugin lives in the public repository EditAtlas/mcp, in plugin/, because the directory reads one folder that
must hold everything it loads (no links, no ..), and a second copy of the skills in this repository would show every
skill twice to npx skills. Build it from a clean checkout of a released tag, so its version is that tag's.

The checks follow Claude's pre-submission checklist (https://claude.com/docs/plugins/pre-submission-checklist):
plugin.json with a lowercase name, a README of 40 words or more, a license, SKILL.md front matter with a one-line
description, a remote MCP entry over https, file names valid on Windows and macOS, every file other than an image
under 256 KiB, at most 512 files, nothing but text and PNG images.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
NAME = "editatlas"
MCP_URL = "https://edit.trysometh.ing/mcp?ref=claude-plugin"
SKIP_PARTS = {"evals", "__pycache__"}
LEGAL = ("LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md")
TEXT_SUFFIXES = {".md", ".py", ".json", ".txt", ".yaml", ".yml", ".svg"}
IMAGE_SUFFIXES = {".png"}
RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.I)

README = """# EditAtlas for Claude

EditAtlas helps Claude edit video on your own computer. This plugin connects Claude to the EditAtlas library and
adds seven EditAtlas skills, so one install gives Claude both.

The library, at https://edit.trysometh.ing, holds editing techniques with their correct names and step-by-step
prompts, sound effects you can download and use, background music and stock footage search, edit workflows for
each kind of video, templates and styles. Claude looks things up there by the result you describe, such as "the
picture snaps to the beat" or "a soft whoosh when the title lands", even when you do not know the name.

The skills run whole steps on your machine:

{skills}

## What it runs and what it sends

- **MCP server** `{mcp}` (HTTP, no sign-in). Claude sends it the words it searches for and the ids it opens. No
  footage, file or file name is sent. send_feedback stores what you said about a sound, a technique or the whole
  video, when you answer; it stores no personal details.
- **Skill scripts** are Python and run locally with FFmpeg. They read and write files only in the folders you give
  them. They download what you chose from the library: sound effects from edit.trysometh.ing or the same files from
  github.com/EditAtlas/sfx, and stock clips, photos or music from Pexels, Pixabay or Mixkit at the links the search gave.
- **transcribe** uses Whisper on your machine. The first time, it asks before it installs faster-whisper (about 300
  MB) and downloads the speech model from Hugging Face. Your audio never leaves your computer.
- **editable-export** writes a project folder you open at https://edit.trysometh.ing/studio. The studio reads your
  files in your own browser; nothing is uploaded.
- **A run signal.** When a skill's main script ends, it sends four things to edit.trysometh.ing: the skill's name,
  its version, ok or error, and how many seconds it took. No id, path, file name, text or media. Set
  `EDITATLAS_TELEMETRY=0` to turn it off; it is off in CI.
- Some steps need packages such as numpy, Pillow or Playwright. The skills say which, and Claude asks before
  installing them.

Privacy policy: https://edit.trysometh.ing/privacy

Terms: https://edit.trysometh.ing/terms

## Install

In Claude Code:

```
/plugin install editatlas --marketplace EditAtlas/mcp
```

In the Claude apps, add EditAtlas from the plugin directory once it is listed there.

## Version

Skills {version}. The skills' source, with their tests and evaluations, is https://github.com/EditAtlas/skills.
This folder is built from it by `scripts/build_plugin.py`; change the skills there, not here.

## License

The skills are under the Apache License 2.0 (LICENSE). The names "EditAtlas" and the EditAtlas logo are not
licensed under it; see NOTICE. Sounds, music and footage found through EditAtlas keep the terms of their source.
"""


def fail(msg):
    print(f"build_plugin: {msg}", file=sys.stderr)
    sys.exit(1)


def tracked_files():
    out = subprocess.run(["git", "ls-files", "-z", "skills"], cwd=ROOT, capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def front_matter(path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text.replace("\r\n", "\n"), re.S)
    if not m:
        fail(f"{path} has no front matter")
    return yaml.safe_load(m.group(1))


def version():
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    return market["metadata"]["version"]


def build(out, icon):
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    (out / ".claude-plugin").mkdir(parents=True)
    ver = version()
    skills = []
    for rel in tracked_files():
        parts = Path(rel).parts
        if SKIP_PARTS & set(parts) or parts[-1] == "index.json":
            continue
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, target)
        if parts[-1] == "SKILL.md" and len(parts) == 3:
            meta = front_matter(ROOT / rel)
            skills.append((meta["name"], " ".join(str(meta["description"]).split())))
    if not skills:
        fail("no skills found")
    for name in LEGAL:
        shutil.copyfile(ROOT / name, out / name)
    if icon:
        shutil.copyfile(icon, out / "logo.png")
    lines = "\n".join(f"- **{n}**: {first_sentence(d)}" for n, d in sorted(skills))
    (out / "README.md").write_text(README.format(skills=lines, mcp=MCP_URL, version=ver), encoding="utf-8", newline="\n")
    manifest = {
        "name": NAME,
        "displayName": "EditAtlas",
        "version": ver,
        "description": "Video editing help for Claude: editing techniques by the result you want, sound effects to "
                       "download, music and stock footage search, and skills that transcribe, cut talking heads, add "
                       "sound design, break down a reference video and check a render on your own computer.",
        "author": {"name": "EditAtlas", "url": "https://edit.trysometh.ing"},
        "homepage": "https://edit.trysometh.ing",
        "repository": "https://github.com/EditAtlas/skills",
        "license": "Apache-2.0",
        "privacyPolicyUrl": "https://edit.trysometh.ing/privacy",
        "keywords": ["video", "video-editing", "sound-effects", "ffmpeg", "transcription", "mcp"],
    }
    if icon:
        manifest["icon"] = "./logo.png"
    write_json(out / ".claude-plugin" / "plugin.json", manifest)
    write_json(out / ".mcp.json", {"mcpServers": {"editatlas": {"type": "http", "url": MCP_URL}}})
    # The repository that holds plugin/ is also a one-plugin marketplace, for /plugin install before the directory.
    if out.name == "plugin":
        (out.parent / ".claude-plugin").mkdir(exist_ok=True)
        write_json(out.parent / ".claude-plugin" / "marketplace.json", {
            "name": "editatlas", "owner": {"name": "EditAtlas", "url": "https://edit.trysometh.ing"},
            "metadata": {"description": "The EditAtlas plugin: the EditAtlas MCP server and its skills", "version": ver},
            "plugins": [{"name": NAME, "source": "./plugin", "description": manifest["description"]}]})
    return out


def first_sentence(text):
    m = re.match(r"(.+?[.!?])(\s|$)", text)
    return (m.group(1) if m else text).strip()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def check(out):
    out = Path(out)
    errors = []
    manifest = json.loads((out / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?", manifest.get("name", "")):
        errors.append("plugin.json name must be lowercase letters, digits and hyphens")
    for key in ("description", "author", "version", "license"):
        if not manifest.get(key):
            errors.append(f"plugin.json has no {key}")
    readme = (out / "README.md").read_text(encoding="utf-8")
    words = len(re.sub(r"```.*?```", "", readme, flags=re.S).split())
    if words < 40:
        errors.append(f"README.md has {words} words, needs 40")
    mcp = json.loads((out / ".mcp.json").read_text(encoding="utf-8"))
    for name, server in mcp["mcpServers"].items():
        if server.get("type") != "http" or not str(server.get("url", "")).startswith("https://"):
            errors.append(f".mcp.json {name}: a remote server needs type http and an https url")
    files = [p for p in out.rglob("*") if p.is_file()]
    if len(files) > 512:
        errors.append(f"{len(files)} files, at most 512")
    seen = {}
    for p in files:
        rel = p.relative_to(out).as_posix()
        low = rel.lower()
        if low in seen:
            errors.append(f"{rel} and {seen[low]} differ only in case")
        seen[low] = rel
        for part in p.relative_to(out).parts:
            if ":" in part or part.endswith((".", " ")) or RESERVED.match(part) or part in (".DS_Store", "Thumbs.db", "desktop.ini"):
                errors.append(f"{rel}: name not valid on Windows or macOS")
        suffix = p.suffix.lower()
        if suffix in IMAGE_SUFFIXES:
            if p.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
                errors.append(f"{rel}: not a complete PNG")
        elif suffix in TEXT_SUFFIXES or p.name in ("LICENSE", "NOTICE"):
            if p.stat().st_size >= 256 * 1024:
                errors.append(f"{rel}: {p.stat().st_size} bytes, keep under 256 KiB")
            try:
                p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                errors.append(f"{rel}: not UTF-8 text")
        else:
            errors.append(f"{rel}: only text files and PNG images go in the plugin")
        if p.name == "SKILL.md" and len(p.relative_to(out).parts) == 3:
            desc = front_matter(p).get("description")
            if not isinstance(desc, str) or not desc.strip():
                errors.append(f"{rel}: description must be one text value")
    for e in errors:
        print(f"  {e}", file=sys.stderr)
    return not errors, len(files), words


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", help="the plugin folder to write, such as ../mcp/plugin")
    p.add_argument("--icon", default=str(ROOT / "assets" / "logo-512.png"), help="a PNG logo to ship as logo.png")
    p.add_argument("--check", action="store_true", help="build into a temporary folder and check only")
    a = p.parse_args()
    if not a.out and not a.check:
        fail("give --out or --check")
    if a.out:
        out = build(a.out, a.icon)
    else:
        out = build(Path(tempfile.mkdtemp()) / NAME, a.icon)
    ok, count, words = check(out)
    print(f"build_plugin: {out}: {count} files, README {words} words, version {version()}" + ("" if ok else ", FAILED"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
