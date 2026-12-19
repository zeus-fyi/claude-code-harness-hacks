# Claude Code Harness Hacks

To keep your custom skills and stop Claude Code from automatically invoking the bundled `claude-api` skill, use [the settings tool](#make-claude-api-manual-only). It works independently of the executable patch.

`patch.py` creates a separate copy of **Claude Code 2.1.353**. By default it removes the paragraph about Fable 5.2 and Mythos 5.2 training limitations that advises extra caution on accelerator kernel optimization. The original executable, account, settings, and saved sessions stay intact.

The optional `--independent-verification` flag also removes two kinds of guidance from the client.

- The system prompt discourages deriving established facts again and favors a single recommendation over an exhaustive survey.
- The Agent tool description and an alternate delegation prompt discourage independent checks of delegated work. The patch keeps the advice about giving a reviewer the code without suggesting a conclusion.

This option leaves the rules about documentation, memory and reading files before editing intact. It removes instructions without adding a requirement to run extra agents or checks.

This is an unofficial client-side edit. It cannot change a model's training, hosted policies, or server-side routing. No improvement in model performance has been established.

## Make claude-api manual only

On macOS or Linux with Python 3.9+, run these commands as the user who runs Claude Code.

```sh
python3 manual_claude_api.py
python3 manual_claude_api.py --check
```

The tool uses `$CLAUDE_CONFIG_DIR/settings.json` when set and `~/.claude/settings.json` otherwise. It merges this [skill visibility setting](https://code.claude.com/docs/en/skills) into the JSON file.

```json
{
  "skillOverrides": {
    "claude-api": "user-invocable-only"
  }
}
```

This applies to the skill by name across topics. Claude can still invoke your other skills. You can type `/claude-api` yourself. If you created a skill with that same name, the override also applies to it. A pre-existing `"off"` or `disableBundledSkills: true` stays in force. Other explicit preferences for this name require manual review.

Start a new conversation to get a clean skill listing. On Claude Code **2.1.353** for macOS Apple Silicon and Linux ARM64, isolated HTTPS tests showed that a fresh request dropped just the `claude-api` entry from the skill listing. A resumed conversation could replay the old listing even with `--system-prompt-snapshot off`. The client still rejected model-initiated calls to the skill in both cases, and a custom test skill loaded successfully. The change does not remove content already present in a conversation.

### Containers and launch templates

For a worker that gets a generated settings file, edit the source template before the worker starts. Point the tool at the actual JSON file used by your launcher. Use a settings-only template without account data when building images.

```sh
python3 manual_claude_api.py --settings ./claude-settings.json
python3 manual_claude_api.py --settings ./claude-settings.json --check
```

`--check` reads only the selected file. It exits successfully for a manual-only or disabled skill. A higher-priority setting can change the effective behavior. The tool accepts plain JSON and refuses malformed files, duplicate keys, symlinks and hard links. A missing file is created with owner-only access. Existing settings are reserialized on change. The tool runs locally and prints no setting values from the file.

### Undo the settings change

```sh
python3 manual_claude_api.py --undo
```

Use the same `--settings` path if you supplied one. This removes a manual-only entry, including one set by hand. It leaves other preferences intact and keeps the file even if it becomes empty.

## Compatibility

The following checks cover the default notice removal.

| Platform | Claude Code | Checks |
| --- | --- | --- |
| macOS Apple Silicon | 2.1.353 | Created, signed, and compared prompts |
| macOS Intel | 2.1.353 | Created and verified the local signature. Runtime untested |
| Linux ARM64 and x86-64, glibc | 2.1.353 | Compared prompts in ARM64 and emulated x86-64 containers |
| macOS Apple Silicon | 2.1.348, 2.1.350, 2.1.351, 2.1.352 | Layout check only |

Requires Python 3.9+ with the standard library. macOS also needs `/usr/bin/codesign`. Use a trusted, original native executable. A shell wrapper, JS launcher, or previously patched copy will fail the check. Other releases may work if the layout and literal match.

The optional verification changes were tested on **2.1.353, macOS Apple Silicon and Linux ARM64 glibc**. Against a local mock, fresh Opus 5.5, Opus 5, Fable 5.2 and Mythos 5.2 requests differed from the notice-only build only in the targeted system prompt and Agent description, excluding request-specific billing metadata. The alternate delegation text was verified in the binary.

## Create a copy

```sh
python3 patch.py --check
python3 patch.py
"$HOME/.local/bin/claude-no-notice" --version
"$HOME/.local/bin/claude-no-notice"
```

The default input is the first `claude` on PATH. If you use a wrapper or want to choose a destination, use the explicit form instead.

```sh
python3 patch.py --source /path/to/original/claude --output ./claude-no-notice
```

To include the independent verification changes, start from the **original** again. The new default output is `~/.local/bin/claude-independent`.

```sh
python3 patch.py --source /path/to/original/claude --independent-verification --check
python3 patch.py --source /path/to/original/claude --independent-verification
"$HOME/.local/bin/claude-independent" --version
```

Start a fresh session or rebuild the cached prompt when resuming an existing conversation on 2.1.353. A plain resume can bring back the old instructions even with a patched executable.

```sh
"$HOME/.local/bin/claude-independent" --system-prompt-snapshot off --resume
```

To revert, launch the original executable and remove the copy. After an update, run the check again and choose a new output path. The patcher refuses to overwrite existing files, including symlinks.

## Linux containers

Run the patcher in a build stage containing Python and the native Linux binary for the target architecture. For example, in a stage where the original lives at `/usr/local/bin/claude`:

```dockerfile
COPY patch.py /tmp/patch.py
RUN python3 /tmp/patch.py --source /usr/local/bin/claude --output /usr/local/bin/claude-no-notice \
    && chmod 0755 /usr/local/bin/claude-no-notice
```

Select `/usr/local/bin/claude-no-notice` as the worker executable. To include both verification changes, add `--independent-verification` to the Python command and use a distinct output path. For shared installations, build once per architecture and mount the result read-only. Supply authentication through the worker's normal runtime configuration. Keep credentials out of the build context.

## What the patcher checks

The script locates the Bun AOT string table and checks bounds, unique references and full SHA-256 digests for every selected string. It clears the 542-byte paragraph in a temporary copy. The optional mode also shortens three strings in place, counting UTF-16 code units where needed. It retains pool offsets, updates lengths, resets cached hashes and zeroes unused bytes. It publishes the result only after all checks succeed. No downloads, logins, or model calls are needed.

On macOS the script verifies the input signature and signs the copy locally with an ad hoc signature. The copy no longer has Anthropic's developer signature. macOS may treat it differently for permissions or keychain access. The compatibility check identifies the paragraph only and does not establish publisher authenticity.

The prompt comparisons used an isolated loopback mock. In a new Fable 5.2 session the only difference was the paragraph and its two separator newlines. The Opus 5.5 control prompt was identical. No real account or hosted inference was used.

Run the synthetic tests with `python3 -m unittest -v`.

## License

[MIT](LICENSE) covers this repository's code and documentation. Claude Code is a separate product and is not distributed here.
