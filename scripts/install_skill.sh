#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
SKILLS_DIR="${REPO_ROOT}/skills"

TARGET=""
FORCE=0
DRY_RUN=0
SYMLINK=0
LIST_ONLY=0
JSON_OUT=0
ITEMS=()

usage() {
  cat <<'EOF'
Usage:
  install_skill.sh --list [--json]
  install_skill.sh <skill-or-category|all> [<more>...] --target <target> [--force] [--dry-run] [--symlink]

Targets:
  claude          -> ~/.claude/skills
  hermes          -> ~/.hermes/skills
  codex           -> ~/.codex/skills
  opencode        -> ~/.config/opencode/skills
  cursor          -> ~/.cursor/skills
  openclaw        -> ~/.openclaw/skills
  gemini          -> ~/.gemini/skills
  agents          -> ~/.agents/skills
  custom:<path>   -> <path>

Arguments:
  <skill-or-category|all>
                  Directory name (e.g. uzi-deep-analysis), YAML frontmatter name
                  (e.g. deep-analysis, EdgarTools), category/skill path, category
                  name (e.g. china-markets), or 'all'. Multiple items allowed.

Options:
  --list          List all available mirrored skills
  --json          Output --list as a JSON array (requires python3)
  --target <t>    Destination harness target (required for installation)
  --force         Overwrite existing skill directory or symlink if present
  --dry-run       Show what would be installed without modifying files
  --symlink       Create a symlink instead of copying (for live git pull updates)
  -h, --help      Show this help message
EOF
}

die() {
  echo "Error: $*" >&2
  exit 1
}

validate_safe_name() {
  local val="$1"
  if [[ -z "$val" ]]; then
    die "Empty skill or category name."
  fi
  if [[ "$val" == *".."* || "$val" == /* || "$val" == *"\\"* || "$val" == *"//"* ]]; then
    die "Invalid name (path traversal or absolute path not allowed): $val"
  fi
  if [[ ! "$val" =~ ^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)?$ ]]; then
    die "Invalid characters in name '$val'. Allowed: [A-Za-z0-9._-] or <category>/<skill>"
  fi
}

resolve_target_dir() {
  local t="$1"
  case "$t" in
    claude)
      echo "${HOME}/.claude/skills"
      ;;
    hermes)
      echo "${HOME}/.hermes/skills"
      ;;
    codex)
      echo "${HOME}/.codex/skills"
      ;;
    opencode)
      echo "${HOME}/.config/opencode/skills"
      ;;
    cursor)
      echo "${HOME}/.cursor/skills"
      ;;
    openclaw)
      echo "${HOME}/.openclaw/skills"
      ;;
    gemini)
      echo "${HOME}/.gemini/skills"
      ;;
    agents)
      echo "${HOME}/.agents/skills"
      ;;
    custom:*)
      local custom_path="${t#custom:}"
      if [[ -z "$custom_path" ]]; then
        die "custom:<path> requires a non-empty path."
      fi
      if [[ "$custom_path" == *".."* ]]; then
        die "Path traversal ('..') is not allowed in custom target path: $custom_path"
      fi
      custom_path="${custom_path/#\~/$HOME}"
      echo "$custom_path"
      ;;
    *)
      die "Unknown target '$t'. Expected: claude|hermes|codex|opencode|cursor|openclaw|gemini|agents|custom:<path>"
      ;;
  esac
}

# Emit tab-separated metadata for all mirrored skills:
# install_id<TAB>frontmatter_name<TAB>category<TAB>rel_path<TAB>standalone<TAB>dir_path
collect_skills_tsv() {
  [[ -d "$SKILLS_DIR" ]] || die "Skills directory not found: $SKILLS_DIR"
  if command -v python3 >/dev/null 2>&1; then
    python3 - "$REPO_ROOT" "$SKILLS_DIR" <<'PY'
import re
import sys
from pathlib import Path

repo_root = Path(sys.argv[1])
skills_dir = Path(sys.argv[2])

COMPANION_RE = re.compile(
    r"(?<![A-Za-z0-9_:])(?:\.\./|\./)*((?:scripts|references|assets|workflows|examples|templates)/[A-Za-z0-9_./-]*)"
)
REL_LINK_RE = re.compile(r"\[[^\]]+\]\(\./([^)#\s]+)\)")
URL_RE = re.compile(r"https?://\S+")

def parse_frontmatter(text: str) -> dict[str, str]:
    m = re.search(r"^---\s*\n(.*?)\n---\s*$", text, re.S | re.M)
    if not m:
        return {}
    out: dict[str, str] = {}
    lines = m.group(1).splitlines()
    i = 0
    while i < len(lines):
        km = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", lines[i])
        i += 1
        if not km:
            continue
        key, val = km.group(1), km.group(2).strip()
        if val in ("|", ">", "|-", ">-", "|+", ">+"):
            block = []
            while i < len(lines) and (not lines[i].strip() or lines[i][:1] in " \t"):
                block.append(lines[i].strip())
                i += 1
            val = " ".join(b for b in block if b)
        else:
            cont = []
            while i < len(lines) and lines[i][:1] in " \t" and lines[i].strip():
                cont.append(lines[i].strip())
                i += 1
            if cont:
                val = " ".join([val, *cont])
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1]
        out[key] = val
    return out

def is_standalone(text: str) -> bool:
    body = re.sub(r"<!--.*?-->", "", text, count=1, flags=re.S)
    body = re.sub(r"^---\s*\n.*?\n---\s*$", "", body.lstrip(), count=1, flags=re.S | re.M)
    body_no_urls = URL_RE.sub(" ", body)
    return not (COMPANION_RE.search(body_no_urls) or REL_LINK_RE.search(body_no_urls))

for f in sorted(skills_dir.glob("*/*/SKILL.md")):
    text = f.read_text(encoding="utf-8", errors="replace")
    fm = parse_frontmatter(text)
    cat = f.parent.parent.name
    install_id = f.parent.name
    fm_name = (fm.get("name") or install_id).replace("\t", " ").strip()
    rel_path = f.relative_to(repo_root).as_posix()
    standalone = "true" if is_standalone(text) else "false"
    print(f"{install_id}\t{fm_name}\t{cat}\t{rel_path}\t{standalone}\t{f.parent}")
PY
    return 0
  fi

  # Pure-bash fallback if python3 is unavailable
  while IFS= read -r skill_file; do
    local rel="${skill_file#${SKILLS_DIR}/}"
    local cat="${rel%%/*}"
    local rest="${rel#*/}"
    local install_id="${rest%/SKILL.md}"
    local fm_name
    fm_name="$(awk '
      /^---[[:space:]]*$/ { fm++; next }
      fm == 1 && /^name:[[:space:]]*/ {
        sub(/^name:[[:space:]]*/, "")
        gsub(/^["'\'']|["'\'']$/, "")
        gsub(/[[:space:]]+$/, "")
        print
        exit
      }
      fm >= 2 { exit }
    ' "$skill_file")"
    [[ -n "$fm_name" ]] || fm_name="$install_id"
    local standalone="true"
    if grep -Eq '(^|[^A-Za-z0-9_:])(\.\./|\./)*(scripts|references|assets|workflows|examples|templates)/|\]\(\./' "$skill_file"; then
      standalone="false"
    fi
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' \
      "$install_id" "$fm_name" "$cat" "skills/${cat}/${install_id}/SKILL.md" "$standalone" "$(dirname "$skill_file")"
  done < <(find "$SKILLS_DIR" -mindepth 3 -maxdepth 3 -name "SKILL.md" -type f | sort)
}

list_skills_json() {
  [[ -d "$SKILLS_DIR" ]] || die "Skills directory not found: $SKILLS_DIR"
  command -v python3 >/dev/null 2>&1 || die "python3 is required for --list --json"
  python3 - "$REPO_ROOT" "$SKILLS_DIR" <<'PY'
import json
import re
import sys
from pathlib import Path

repo_root = Path(sys.argv[1])
skills_dir = Path(sys.argv[2])

COMPANION_RE = re.compile(
    r"(?<![A-Za-z0-9_:])(?:\.\./|\./)*((?:scripts|references|assets|workflows|examples|templates)/[A-Za-z0-9_./-]*)"
)
REL_LINK_RE = re.compile(r"\[[^\]]+\]\(\./([^)#\s]+)\)")
URL_RE = re.compile(r"https?://\S+")

def parse_frontmatter(text: str) -> dict[str, str]:
    m = re.search(r"^---\s*\n(.*?)\n---\s*$", text, re.S | re.M)
    if not m:
        return {}
    out: dict[str, str] = {}
    lines = m.group(1).splitlines()
    i = 0
    while i < len(lines):
        km = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", lines[i])
        i += 1
        if not km:
            continue
        key, val = km.group(1), km.group(2).strip()
        if val in ("|", ">", "|-", ">-", "|+", ">+"):
            block = []
            while i < len(lines) and (not lines[i].strip() or lines[i][:1] in " \t"):
                block.append(lines[i].strip())
                i += 1
            val = " ".join(b for b in block if b)
        else:
            cont = []
            while i < len(lines) and lines[i][:1] in " \t" and lines[i].strip():
                cont.append(lines[i].strip())
                i += 1
            if cont:
                val = " ".join([val, *cont])
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1]
        out[key] = val
    return out

def is_standalone(text: str) -> bool:
    body = re.sub(r"<!--.*?-->", "", text, count=1, flags=re.S)
    body = re.sub(r"^---\s*\n.*?\n---\s*$", "", body.lstrip(), count=1, flags=re.S | re.M)
    body_no_urls = URL_RE.sub(" ", body)
    return not (COMPANION_RE.search(body_no_urls) or REL_LINK_RE.search(body_no_urls))

items = []
for f in sorted(skills_dir.glob("*/*/SKILL.md")):
    text = f.read_text(encoding="utf-8", errors="replace")
    fm = parse_frontmatter(text)
    cat = f.parent.parent.name
    install_id = f.parent.name
    items.append({
        "install_id": install_id,
        "frontmatter_name": fm.get("name") or install_id,
        "category": cat,
        "path": f.relative_to(repo_root).as_posix(),
        "standalone": is_standalone(text),
        "description": re.sub(r"\s+", " ", fm.get("description", "")).strip(),
    })

print(json.dumps(items, ensure_ascii=False, indent=2))
PY
}

list_skills() {
  if [[ "$JSON_OUT" -eq 1 ]]; then
    list_skills_json
    return 0
  fi

  local count=0
  local current_cat=""
  while IFS=$'\t' read -r install_id fm_name cat rel_path standalone _dir_path; do
    if [[ "$cat" != "$current_cat" ]]; then
      echo "[$cat]"
      current_cat="$cat"
    fi
    local tags=""
    if [[ "$fm_name" != "$install_id" ]]; then
      tags="name: ${fm_name}, "
    fi
    if [[ "$standalone" == "true" ]]; then
      tags="${tags}standalone"
    else
      tags="${tags}companion-refs"
    fi
    echo "  - ${install_id}  (${tags}; ${cat}/${install_id})"
    count=$((count + 1))
  done < <(collect_skills_tsv)
  echo "Total: ${count} skills"
}

install_one_skill() {
  local src_dir="$1"
  local dest_root="$2"
  local fm_name="${3:-}"
  local skill_name
  skill_name="$(basename "$src_dir")"
  local dest_dir="${dest_root}/${skill_name}"
  local alias_note=""
  if [[ -n "$fm_name" && "$fm_name" != "$skill_name" ]]; then
    alias_note=" (frontmatter: ${fm_name})"
  fi

  if [[ -e "$dest_dir" || -L "$dest_dir" ]]; then
    if [[ "$FORCE" -eq 0 ]]; then
      echo "[SKIP] ${skill_name}${alias_note} -> ${dest_dir} (already exists; use --force to overwrite)"
      return 0
    fi
    if [[ "$DRY_RUN" -eq 1 ]]; then
      if [[ "$SYMLINK" -eq 1 ]]; then
        echo "[DRY-RUN] Would overwrite ${dest_dir} with symlink -> ${src_dir}"
      else
        echo "[DRY-RUN] Would overwrite ${dest_dir} from ${src_dir}"
      fi
      return 0
    fi
    if [[ -L "$dest_dir" ]]; then
      rm -f -- "$dest_dir"
    else
      rm -rf -- "$dest_dir"
    fi
  fi

  if [[ "$DRY_RUN" -eq 1 ]]; then
    if [[ "$SYMLINK" -eq 1 ]]; then
      echo "[DRY-RUN] Would symlink ${skill_name}${alias_note} -> ${dest_dir} (-> ${src_dir})"
    else
      echo "[DRY-RUN] Would install ${skill_name}${alias_note} -> ${dest_dir}"
    fi
  else
    mkdir -p -- "$dest_root"
    if [[ "$SYMLINK" -eq 1 ]]; then
      ln -s -- "$src_dir" "$dest_dir"
      echo "[OK] Symlinked ${skill_name}${alias_note} -> ${dest_dir} (-> ${src_dir})"
    else
      cp -R -- "$src_dir" "$dest_dir"
      echo "[OK] Installed ${skill_name}${alias_note} -> ${dest_dir}"
    fi
  fi
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --list)
      LIST_ONLY=1
      shift
      ;;
    --json)
      JSON_OUT=1
      shift
      ;;
    --target)
      [[ $# -ge 2 ]] || die "--target requires an argument."
      TARGET="$2"
      shift 2
      ;;
    --target=*)
      TARGET="${1#--target=}"
      shift
      ;;
    --force)
      FORCE=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --symlink)
      SYMLINK=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    -*)
      die "Unknown option: $1"
      ;;
    *)
      ITEMS+=("$1")
      shift
      ;;
  esac
done

if [[ "$LIST_ONLY" -eq 1 ]]; then
  list_skills
  exit 0
fi

if [[ "$JSON_OUT" -eq 1 ]]; then
  die "--json is only supported together with --list."
fi

[[ "${#ITEMS[@]}" -gt 0 ]] || { usage >&2; die "Missing <skill-or-category|all>."; }
[[ -n "$TARGET" ]] || { usage >&2; die "Missing --target <target>."; }

DEST_ROOT="$(resolve_target_dir "$TARGET")"

# Load skill catalog once for name/frontmatter/category resolution
SKILL_IDS=()
SKILL_FM_NAMES=()
SKILL_CATS=()
SKILL_DIRS=()

while IFS=$'\t' read -r install_id fm_name cat _rel_path _standalone dir_path; do
  SKILL_IDS+=("$install_id")
  SKILL_FM_NAMES+=("$fm_name")
  SKILL_CATS+=("$cat")
  SKILL_DIRS+=("$dir_path")
done < <(collect_skills_tsv)

[[ "${#SKILL_DIRS[@]}" -gt 0 ]] || die "No mirrored skills found under ${SKILLS_DIR}"

RESOLVED_INDICES=()
declare -A SEEN_IDX=()

queue_index() {
  local idx="$1"
  if [[ -z "${SEEN_IDX[$idx]:-}" ]]; then
    SEEN_IDX["$idx"]=1
    RESOLVED_INDICES+=("$idx")
  fi
}

for item in "${ITEMS[@]}"; do
  validate_safe_name "$item"

  if [[ "$item" == "all" ]]; then
    for idx in "${!SKILL_DIRS[@]}"; do
      queue_index "$idx"
    done
    continue
  fi

  # 1. Explicit <category>/<install_id>
  if [[ "$item" == */* ]]; then
    matched_idx=()
    item_lower="${item,,}"
    for idx in "${!SKILL_DIRS[@]}"; do
      pair="${SKILL_CATS[$idx]}/${SKILL_IDS[$idx]}"
      if [[ "$pair" == "$item" ]]; then
        matched_idx=("$idx")
        break
      elif [[ "${pair,,}" == "$item_lower" ]]; then
        matched_idx+=("$idx")
      fi
    done
    if [[ "${#matched_idx[@]}" -eq 0 ]]; then
      die "Skill path not found: ${item} (run --list to see available skills)"
    elif [[ "${#matched_idx[@]}" -gt 1 ]]; then
      die "Ambiguous skill path '${item}'"
    fi
    queue_index "${matched_idx[0]}"
    continue
  fi

  # 2. Exact category match
  cat_matches=()
  for idx in "${!SKILL_DIRS[@]}"; do
    if [[ "${SKILL_CATS[$idx]}" == "$item" ]]; then
      cat_matches+=("$idx")
    fi
  done
  if [[ "${#cat_matches[@]}" -gt 0 ]]; then
    for idx in "${cat_matches[@]}"; do
      queue_index "$idx"
    done
    continue
  fi

  # 3. Exact directory name (install_id) match
  id_matches=()
  for idx in "${!SKILL_DIRS[@]}"; do
    if [[ "${SKILL_IDS[$idx]}" == "$item" ]]; then
      id_matches+=("$idx")
    fi
  done
  if [[ "${#id_matches[@]}" -eq 1 ]]; then
    queue_index "${id_matches[0]}"
    continue
  elif [[ "${#id_matches[@]}" -gt 1 ]]; then
    die "Ambiguous skill directory name '${item}' matched multiple categories"
  fi

  # 4. Exact YAML frontmatter name: match
  fm_matches=()
  for idx in "${!SKILL_DIRS[@]}"; do
    if [[ "${SKILL_FM_NAMES[$idx]}" == "$item" ]]; then
      fm_matches+=("$idx")
    fi
  done
  if [[ "${#fm_matches[@]}" -eq 1 ]]; then
    queue_index "${fm_matches[0]}"
    continue
  elif [[ "${#fm_matches[@]}" -gt 1 ]]; then
    die "Ambiguous frontmatter name '${item}' matched multiple skills"
  fi

  # 5. Case-insensitive fallback (category, install_id, frontmatter_name)
  item_lower="${item,,}"
  ci_cat_matches=()
  for idx in "${!SKILL_DIRS[@]}"; do
    if [[ "${SKILL_CATS[$idx],,}" == "$item_lower" ]]; then
      ci_cat_matches+=("$idx")
    fi
  done
  if [[ "${#ci_cat_matches[@]}" -gt 0 ]]; then
    for idx in "${ci_cat_matches[@]}"; do
      queue_index "$idx"
    done
    continue
  fi

  ci_skill_matches=()
  for idx in "${!SKILL_DIRS[@]}"; do
    if [[ "${SKILL_IDS[$idx],,}" == "$item_lower" || "${SKILL_FM_NAMES[$idx],,}" == "$item_lower" ]]; then
      ci_skill_matches+=("$idx")
    fi
  done
  if [[ "${#ci_skill_matches[@]}" -eq 1 ]]; then
    queue_index "${ci_skill_matches[0]}"
    continue
  elif [[ "${#ci_skill_matches[@]}" -gt 1 ]]; then
    die "Ambiguous case-insensitive skill name '${item}' matched multiple skills"
  fi

  die "Skill or category not found: ${item} (run --list to see available skills)"
done

for idx in "${RESOLVED_INDICES[@]}"; do
  install_one_skill "${SKILL_DIRS[$idx]}" "$DEST_ROOT" "${SKILL_FM_NAMES[$idx]}"
done
