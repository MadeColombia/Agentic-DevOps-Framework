#!/usr/bin/env bash
# Contract tests for all 5 skills, internal references/templates/scripts links,
# shell syntax checks across the entire repo, and orchestration/repos.sh commands.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

REPOS_SH="$ROOT_DIR/.agents/skills/orchestration/repos.sh"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

failures=0

assert_pass() {
  local label="$1"
  shift
  if "$@" >/dev/null 2>&1; then
    echo "  PASS: $label"
  else
    echo "  FAIL (expected pass): $label"
    failures=$((failures + 1))
  fi
}

echo "1. Verifying all 5 SKILL.md files are complete (no TODO stubs) and reference real files"
ruby -ryaml -e '
  errors = []
  def check(errors, cond, msg)
    if cond
      puts "  PASS: #{msg}"
    else
      puts "  FAIL: #{msg}"
      errors << msg
    end
  end

  skills = %w[setup understand-and-plan develop-and-validate deliver orchestration]
  skills.each do |skill|
    dir = File.join(".agents", "skills", skill)
    md_path = File.join(dir, "SKILL.md")
    content = File.read(md_path)
    check(errors, !content.match?(/\bTODO\b/i), "#{md_path} contains no TODO stubs")
    check(errors, content.lines.length >= 25, "#{md_path} has full procedure (#{content.lines.length} lines)")

    # Verify every references/... templates/... scripts/... mention (local or cross-skill) exists
    content.scan(%r{(?:\.agents/skills/[a-z-]+/)?(?:references|templates|scripts)/[A-Za-z0-9._\-/]+}).uniq.each do |rel|
      next if rel.end_with?("/")
      candidate_local = File.join(dir, rel)
      candidate_root = rel
      exists = File.exist?(candidate_local) || File.exist?(candidate_root)
      check(errors, exists, "#{md_path} reference \"#{rel}\" exists")
    end
  end

  expected_refs = %w[
    .agents/skills/setup/references/mcp-catalog.yaml
    .agents/skills/setup/references/layouts-and-runtimes.md
    .agents/skills/understand-and-plan/references/readiness-and-on-hold.md
    .agents/skills/understand-and-plan/references/provider-operations.md
    .agents/skills/deliver/references/doc-impact-checklist.md
    .agents/skills/deliver/references/provider-delivery.md
  ]
  expected_refs.each do |ref|
    check(errors, File.exist?(ref) && !File.read(ref).strip.empty?, "#{ref} exists and is non-empty")
  end

  exit 1 if errors.any?
' || failures=$((failures + 1))

echo "2. Running bash -n (and shellcheck if installed) on all framework shell scripts"
while IFS= read -r sh_file; do
  assert_pass "bash -n $sh_file" bash -n "$sh_file"
  if command -v shellcheck >/dev/null 2>&1; then
    assert_pass "shellcheck $sh_file" shellcheck -x "$sh_file"
  fi
done < <(find scripts tests .agents -type f \( -name '*.sh' -o -name 'pre-commit' -o -name 'pre-push' \) | sort)

echo "3. Testing orchestration/repos.sh (list, status, pull, sync-settings)"
WS_DIR="$TMP_DIR/workspace"
mkdir -p "$WS_DIR/config" "$WS_DIR/.claude"

REMOTE_A="$TMP_DIR/remote-a.git"
REPO_A="$TMP_DIR/repo-a"
REPO_B="$TMP_DIR/repo-b"

git init --bare -b main "$REMOTE_A" >/dev/null 2>&1
git init -b main "$REPO_A" >/dev/null 2>&1
git -C "$REPO_A" config user.email "test@example.com"
git -C "$REPO_A" config user.name "Test User"
git -C "$REPO_A" remote add origin "$REMOTE_A"
echo "v1" > "$REPO_A/file.txt"
git -C "$REPO_A" add file.txt
git -C "$REPO_A" commit -m "chore: init a" >/dev/null 2>&1
git -C "$REPO_A" push -u origin main >/dev/null 2>&1

# Push a second commit to remote-a via a temporary clone so repo-a can fast-forward pull
CLONE_A="$TMP_DIR/clone-a"
git clone "$REMOTE_A" "$CLONE_A" >/dev/null 2>&1
git -C "$CLONE_A" config user.email "test@example.com"
git -C "$CLONE_A" config user.name "Test User"
echo "v2" >> "$CLONE_A/file.txt"
git -C "$CLONE_A" add file.txt
git -C "$CLONE_A" commit -m "feat: upstream update" >/dev/null 2>&1
git -C "$CLONE_A" push origin main >/dev/null 2>&1

# Repo B is dirty on a feature branch (must be skipped safely by pull)
git init -b main "$REPO_B" >/dev/null 2>&1
git -C "$REPO_B" config user.email "test@example.com"
git -C "$REPO_B" config user.name "Test User"
echo "b1" > "$REPO_B/b.txt"
git -C "$REPO_B" add b.txt
git -C "$REPO_B" commit -m "chore: init b" >/dev/null 2>&1
git -C "$REPO_B" checkout -b feature/US-201-wip >/dev/null 2>&1
echo "dirty" >> "$REPO_B/b.txt"

cat > "$WS_DIR/config/repos.yaml" <<'EOF'
layout: "alongside"
repos:
  - name: "repo-a"
    path: "../repo-a"
    default_branch: "main"
  - name: "repo-b"
    path: "../repo-b"
    default_branch: "main"
EOF

cp "$ROOT_DIR/.claude/settings.json" "$WS_DIR/.claude/settings.json"

LIST_OUT="$(bash "$REPOS_SH" list --workspace "$WS_DIR")"
assert_pass "repos.sh list reports repo-a and repo-b as OK" \
  ruby -e 's = ARGV[0]; raise unless s.include?("repo-a\t../repo-a\tmain\tOK") && s.include?("repo-b\t../repo-b\tmain\tOK")' "$LIST_OUT"

STATUS_OUT="$(bash "$REPOS_SH" status --workspace "$WS_DIR")"
assert_pass "repos.sh status reports clean repo-a and dirty feature branch on repo-b" \
  ruby -e 's = ARGV[0]; raise unless s.include?("repo-a (../repo-a): branch=main clean") && s.include?("repo-b (../repo-b): branch=feature/US-201-wip dirty")' "$STATUS_OUT"

PULL_OUT="$(bash "$REPOS_SH" pull --workspace "$WS_DIR")"
assert_pass "repos.sh pull fast-forwards clean default repo-a and skips feature branch repo-b" \
  ruby -e 's = ARGV[0]; raise unless s.include?("repo-a: PULLED (main)") && s.include?("repo-b: SKIPPED")' "$PULL_OUT"
assert_pass "repo-a received upstream commit v2 after pull" grep -q "^v2$" "$REPO_A/file.txt"

assert_pass "repos.sh sync-settings succeeds" bash "$REPOS_SH" sync-settings --workspace "$WS_DIR"
assert_pass "sync-settings updates additionalDirectories while preserving deny/ask/env" ruby -rjson -e '
  s = JSON.parse(File.read(ARGV[0]))
  dirs = s.dig("permissions", "additionalDirectories")
  raise "dirs=#{dirs.inspect}" unless dirs == ["../repo-a", "../repo-b"]
  raise "lost deny" unless s.dig("permissions", "deny").is_a?(Array) && !s.dig("permissions", "deny").empty?
  raise "lost ask" unless s.dig("permissions", "ask").is_a?(Array) && !s.dig("permissions", "ask").empty?
  raise "lost env" unless s.dig("env", "CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD") == "1"
' "$WS_DIR/.claude/settings.json"

if [ "$failures" -gt 0 ]; then
  echo ""
  echo "FAILED with $failures failure(s)."
  exit 1
fi

echo ""
echo "ALL SKILL CONTRACT & REPOS.SH CHECKS PASSED."
