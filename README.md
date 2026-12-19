# Claude Code Harness Hacks

`patch.py` creates a separate copy of **Claude Code 2.1.353** with one change to the built-in system prompt. It removes the paragraph about Fable 5.2 and Mythos 5.2 training limitations that advises extra caution on accelerator kernel optimization. The original executable, account, settings, and saved sessions stay intact.

This is an unofficial client-side edit. It cannot change a model's training, hosted policies, or server-side routing. No improvement in model performance has been established.

## Compatibility

| Platform | Claude Code | Checks |
| --- | --- | --- |
| macOS Apple Silicon | 2.1.353 | Created, signed, and compared prompts |
| macOS Intel | 2.1.353 | Created and verified the local signature. Runtime untested |
| Linux ARM64 and x86-64, glibc | 2.1.353 | Compared prompts in ARM64 and emulated x86-64 containers |
| macOS Apple Silicon | 2.1.348, 2.1.350, 2.1.351, 2.1.352 | Layout check only |

Requires Python 3.9+ with the standard library. macOS also needs `/usr/bin/codesign`. Use a trusted, original native executable. A shell wrapper, JS launcher, or previously patched copy will fail the check. Other releases may work if the layout and literal match.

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

Start a fresh session. Resumed sessions can reuse a saved system prompt. To revert, launch the original executable and remove the copy. After an update, run the check again and choose a new output path. The patcher refuses to overwrite existing files, including symlinks.

## Linux containers

Run the patcher in a build stage containing Python and the native Linux binary for the target architecture. For example, in a stage where the original lives at `/usr/local/bin/claude`:

```dockerfile
COPY patch.py /tmp/patch.py
RUN python3 /tmp/patch.py --source /usr/local/bin/claude --output /usr/local/bin/claude-no-notice \
    && chmod 0755 /usr/local/bin/claude-no-notice
```

Select `/usr/local/bin/claude-no-notice` as the worker executable. For shared installations, build once per architecture and mount the result read-only. Supply authentication through the worker's normal runtime configuration. Keep credentials out of the build context.

## What the patcher checks

The script locates the Bun AOT string table, validates its bounds and the unique reference, and checks the entire 542-byte paragraph against a fixed SHA-256 digest. In a temporary copy it clears the text, its length, and its cached string hash. It publishes the result only after all checks succeed. No downloads, logins, or model calls are needed.

On macOS the script verifies the input signature and signs the copy locally with an ad hoc signature. The copy no longer has Anthropic's developer signature. macOS may treat it differently for permissions or keychain access. The compatibility check identifies the paragraph only and does not establish publisher authenticity.

The prompt comparisons used an isolated loopback mock. In a new Fable 5.2 session the only difference was the paragraph and its two separator newlines. The Opus 5.5 control prompt was identical. No real account or hosted inference was used.

Run the synthetic tests with `python3 -m unittest -v`.

## License

[MIT](LICENSE) covers this repository's code and documentation. Claude Code is a separate product and is not distributed here.
