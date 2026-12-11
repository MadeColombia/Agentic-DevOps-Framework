#!/usr/bin/env bash
# MCP setup from the bundled catalog (.agents/skills/setup/references/mcp-catalog.yaml).
#
# Usage:
#   mcp.sh render --runtime <claude-code|github-copilot|codex> (--providers <csv> | --from-config <providers.yaml>) [--output <path>]
#   mcp.sh check  (--providers <csv> | --from-config <providers.yaml>)
#
# render: writes a secret-free MCP config. With --output, an existing file is merged: only the
#         catalog servers being rendered are replaced; every other server and setting is kept.
# check:  sends a real MCP `initialize` to each HTTP server and reports OK / SIGN IN / FAIL.
#         Tokens come from the env var or the catalog's token_command and are never printed.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CATALOG_PATH="${ADF_MCP_CATALOG:-$SCRIPT_DIR/../references/mcp-catalog.yaml}"

usage() {
  cat >&2 <<'EOF'
Usage:
  mcp.sh render --runtime <claude-code|github-copilot|codex> (--providers <csv> | --from-config <providers.yaml>) [--output <path>]
  mcp.sh check  (--providers <csv> | --from-config <providers.yaml>)
EOF
  exit 2
}

COMMAND="${1:-}"
[ $# -gt 0 ] && shift
case "$COMMAND" in
  render|check) ;;
  *) usage ;;
esac

RUNTIME=""
PROVIDERS=""
FROM_CONFIG=""
OUTPUT_PATH=""

while [ $# -gt 0 ]; do
  case "$1" in
    --runtime) [ $# -ge 2 ] || usage; RUNTIME="$2"; shift 2 ;;
    --providers) [ $# -ge 2 ] || usage; PROVIDERS="$2"; shift 2 ;;
    --from-config) [ $# -ge 2 ] || usage; FROM_CONFIG="$2"; shift 2 ;;
    --output) [ $# -ge 2 ] || usage; OUTPUT_PATH="$2"; shift 2 ;;
    *) echo "ERROR: Unknown argument: $1" >&2; usage ;;
  esac
done

if [ "$COMMAND" = "render" ]; then
  case "$RUNTIME" in
    claude-code|github-copilot|codex) ;;
    *) echo "ERROR: --runtime must be claude-code, github-copilot, or codex" >&2; usage ;;
  esac
fi

[ -n "$PROVIDERS" ] || [ -n "$FROM_CONFIG" ] || { echo "ERROR: --providers or --from-config is required" >&2; usage; }
[ -f "$CATALOG_PATH" ] || { echo "ERROR: MCP catalog not found at $CATALOG_PATH" >&2; exit 1; }
[ -z "$FROM_CONFIG" ] || [ -f "$FROM_CONFIG" ] || { echo "ERROR: providers config not found at $FROM_CONFIG" >&2; exit 1; }
command -v ruby >/dev/null 2>&1 || { echo "ERROR: ruby is required." >&2; exit 1; }

# NOTE: the Ruby below sits inside a bash single-quoted string, so it must not contain single quotes (use \x27).
ruby -ryaml -rjson -rfileutils -rnet/http -ruri -e '
  command, catalog_path, runtime, providers_csv, from_config, output_path = ARGV
  all_providers = (YAML.safe_load(File.read(catalog_path)) || {})["providers"] || {}

  # --- Resolve providers (shared by render and check) ---
  requested = providers_csv.split(",").map(&:strip).reject(&:empty?)
  unless from_config.empty?
    cfg = YAML.safe_load(File.read(from_config)) || {}
    %w[issue_tracker docs git].map { |k| cfg.dig(k, "type").to_s }.reject(&:empty?).each do |t|
      match = all_providers.find { |_, p| (p["maps_from"] || []).include?(t) }
      if match
        requested << match[0]
      elsif !%w[repo-docs none].include?(t)
        warn "WARNING: no MCP catalog entry serves provider type \"#{t}\"; skipping it."
      end
    end
  end
  requested.uniq!
  abort "ERROR: no MCP providers selected (check --providers or the types in #{from_config})." if requested.empty?
  unknown = requested.reject { |p| all_providers.key?(p) }
  abort "ERROR: Unknown provider(s): #{unknown.join(", ")}. Available: #{all_providers.keys.join(", ")}" unless unknown.empty?

  def native_oauth?(p, runtime)
    (p.dig("auth", "native_oauth_runtimes") || []).include?(runtime)
  end

  # --- render ---
  def render(all_providers, requested, runtime, output_path)
    env_ref = ->(var) { runtime == "claude-code" ? "${#{var}}" : "${env:#{var}}" }
    toml_key = ->(name) { name.gsub(/[^A-Za-z0-9_]/, "_") }

    case runtime
    when "claude-code", "github-copilot"
      root_key = runtime == "claude-code" ? "mcpServers" : "servers"
      servers = {}
      requested.each do |name|
        p = all_providers[name]
        entry = { "type" => p["transport"] }
        if p["transport"] == "http"
          entry["url"] = p["url"]
          if p.dig("auth", "type") == "env_bearer" && !native_oauth?(p, runtime)
            token_cmd = p.dig("auth", "token_command")
            if runtime == "claude-code" && token_cmd
              # Claude Code runs this on each connect, so the token never lands in a file or env var.
              entry["headersHelper"] = %(printf \x27{"Authorization":"Bearer %s"}\x27 "$(#{token_cmd})")
            else
              entry["headers"] = { "Authorization" => "Bearer #{env_ref.(p.dig("auth", "env_var"))}" }
            end
          end
        elsif p["transport"] == "stdio"
          entry["command"] = p["command"]
          entry["args"] = (p["args"] || []).map { |a| runtime == "github-copilot" ? a.gsub(/\$\{([A-Z0-9_]+)\}/, "${env:\\1}") : a }
          env_vars = p.dig("auth", "env_vars") || []
          entry["env"] = env_vars.to_h { |ev| [ev, env_ref.(ev)] } unless env_vars.empty?
        end
        servers[name] = entry
      end

      doc = {}
      if !output_path.empty? && File.exist?(output_path) && !File.read(output_path).strip.empty?
        begin
          doc = JSON.parse(File.read(output_path))
        rescue JSON::ParserError => e
          abort "ERROR: #{output_path} is not valid JSON (#{e.message}); fix or remove it, nothing was changed."
        end
        unless doc.is_a?(Hash) && (doc[root_key].nil? || doc[root_key].is_a?(Hash))
          abort "ERROR: #{output_path} has an unexpected shape; nothing was changed."
        end
      end
      doc[root_key] = (doc[root_key] || {}).merge(servers)
      JSON.pretty_generate(doc)

    when "codex"
      blocks = requested.map do |name|
        p = all_providers[name]
        lines = ["[mcp_servers.#{toml_key.(name)}]"]
        if p["transport"] == "http"
          lines << "url = #{p["url"].to_json}"
          if p.dig("auth", "type") == "env_bearer" && !native_oauth?(p, runtime)
            lines << "bearer_token_env_var = #{p.dig("auth", "env_var").to_json}"
          end
        elsif p["transport"] == "stdio"
          lines << "command = #{p["command"].to_json}"
          lines << "args = [#{(p["args"] || []).map(&:to_json).join(", ")}]"
          env_vars = p.dig("auth", "env_vars") || []
          lines << "env_vars = [#{env_vars.map(&:to_json).join(", ")}]" unless env_vars.empty?
        end
        lines.join("\n")
      end

      existing = (!output_path.empty? && File.exist?(output_path)) ? File.read(output_path) : ""
      if existing.strip.empty?
        kept = "# Generated by Agentic DevOps Framework setup (no secrets stored here).\n"
      else
        # Drop only the tables we are about to rewrite (and their sub-tables); keep everything else verbatim.
        managed = requested.map { |n| Regexp.escape(toml_key.(n)) }.join("|")
        header_re = /\A\s*\[mcp_servers\.(#{managed})(\.[^\]]*)?\]\s*(#.*)?\z/
        skipping = false
        kept = existing.lines.reject { |line|
          skipping = !!(line.chomp =~ header_re) if line =~ /\A\s*\[/
          skipping
        }.join.rstrip + "\n"
      end
      kept + "\n" + blocks.join("\n\n")
    end
  end

  # --- check ---
  def mcp_initialize(url, token)
    uri = URI(url)
    req = Net::HTTP::Post.new(uri)
    req["Content-Type"] = "application/json"
    req["Accept"] = "application/json, text/event-stream"
    req["Authorization"] = "Bearer #{token}" if token
    req.body = { jsonrpc: "2.0", id: 1, method: "initialize",
                 params: { protocolVersion: "2025-06-18", capabilities: {},
                           clientInfo: { name: "adf-check-mcp", version: "1" } } }.to_json
    Net::HTTP.start(uri.host, uri.port, use_ssl: uri.scheme == "https", open_timeout: 10, read_timeout: 15) do |http|
      http.request(req).code.to_i
    end
  end

  def check(all_providers, requested)
    failures = 0
    puts "Checking MCP servers: #{requested.join(", ")}"
    requested.each do |name|
      p = all_providers[name]
      label = p["display_name"] || name
      auth = p["auth"] || {}

      if p["transport"] != "http"
        missing = (auth["env_vars"] || []).select { |v| ENV[v].to_s.strip.empty? }
        if missing.empty?
          puts "  OK:      #{label} (local #{p["command"]} server; starts when your runtime calls it)"
        else
          puts "  FAIL:    #{label} needs #{missing.join(", ")} exported. #{auth["instructions"]}"
          failures += 1
        end
        next
      end

      token = auth["type"] == "env_bearer" ? ENV[auth["env_var"]].to_s.strip : nil
      if token && token.empty? && auth["token_command"]
        token = `#{auth["token_command"]} 2>/dev/null`.strip rescue ""
      end
      if token && token.empty?
        how = auth["token_command"] ? "#{auth["env_var"]} is not set and `#{auth["token_command"]}` gave no token." : "#{auth["env_var"]} is not set."
        puts "  FAIL:    #{label}: #{how} #{auth["instructions"]}"
        failures += 1
        next
      end

      begin
        code = mcp_initialize(p["url"], token)
      rescue StandardError => e
        puts "  FAIL:    #{label}: cannot reach #{p["url"]} (#{e.class})"
        failures += 1
        next
      end

      if code.between?(200, 299)
        puts "  OK:      #{label} accepted the connection (HTTP #{code})"
      elsif code == 401 && auth["type"] == "oauth"
        puts "  SIGN IN: #{label} is reachable and asks for browser OAuth. #{auth["instructions"]}"
      elsif token && [400, 401, 403].include?(code) # GitHub answers 400 to a malformed token
        puts "  FAIL:    #{label} rejected the token (HTTP #{code}). Check it is current and has the needed scopes."
        failures += 1
      else
        puts "  FAIL:    #{label} answered HTTP #{code} at #{p["url"]}"
        failures += 1
      end
    end

    if failures > 0
      puts "\nMCP CHECK FAILED: #{failures} server(s) not ready."
      exit 1
    end
    puts "\nMCP CHECK PASSED. Finish any SIGN IN step in your runtime (e.g. /mcp), then confirm the servers are listed as connected."
  end

  if command == "check"
    check(all_providers, requested)
  else
    rendered = render(all_providers, requested, runtime, output_path)
    if output_path.empty?
      puts rendered
    else
      FileUtils.mkdir_p(File.dirname(output_path))
      File.write(output_path, rendered.rstrip + "\n")
      puts "Generated #{runtime} MCP config at #{output_path} (servers: #{requested.join(", ")})"
    end
  end
' "$COMMAND" "$CATALOG_PATH" "$RUNTIME" "$PROVIDERS" "$FROM_CONFIG" "$OUTPUT_PATH"
