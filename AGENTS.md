# AGENTS.md

Guidance for AI coding agents (Claude Code, Codex, etc.) working in this
repository. Humans should start with [README.md](README.md); this file
restates the contribution rules in the operational order an agent needs them.
License-acceptability questions — whether a particular license text is
acceptable for inclusion — are governed by
[LICENSE-CRITERIA.md](LICENSE-CRITERIA.md).

## What this repository is

This is **linux-firmware**, the upstream collection of binary firmware images
loaded by the Linux kernel at runtime. It is *not* a normal software project:

- The payload is **normally binary blobs** rather than source you build here —
  though contributors *may* provide source, and it's welcome where the firmware
  owner permits it (see `keyspan_pda/` for a built-from-source example). The
  large majority are redistributed binaries.
- The most important file is **`WHENCE.json`** (validated against
  **`whence.schema.json`**) — a structured, machine-readable manifest that
  records the origin, license, redistribution terms, and host architecture
  metadata of *every* file.
- The repository's core value is **licensing provenance**, not code. Most of
  the rules below exist to keep that provenance accurate and auditable.

Upstream lives at <https://gitlab.com/kernel-firmware/linux-firmware.git>.

## Golden rules (read before any change)

1. **Every file in git must be accounted for** — *almost always* by a
   `WHENCE.json` entry. Adding a firmware blob without one breaks the build;
   removing or renaming one without updating `WHENCE.json` does too. There are
   two kinds of exception:
   - **Repository tooling/metadata** (this file, `README.md`,
     `check_whence.py`, `whence.schema.json`, etc.) is registered in the
     `known_files` allowlist *inside* `check_whence.py`.
   - **License texts** live in the `LICENSES/` directory and are accounted for
     by being referenced from a section's `license.files` array in
     `WHENCE.json` (e.g. `"files": ["LICENCE.foo"]`) — not by a firmware
     `files` entry.

   If `make check` reports a file is unaccounted for, place it in the right
   bucket above. **Don't add tooling or license files to `WHENCE.json` as
   firmware `files` entries** to silence a check (see "Things to leave alone").
2. **Never invent license information.** The license and the redistributability
   of a blob are facts that come from the firmware's owner — usually conveyed
   in the submitter's commit and `Signed-off-by`. If you don't have it, don't
   guess. Surface the gap to the user instead. When evaluating whether a
   license *text* is acceptable, apply the criteria in
   [LICENSE-CRITERIA.md](LICENSE-CRITERIA.md) sections 3.1–3.3 — do not guess
   at acceptability, and do not fabricate the underlying license facts.
3. **Always run `make check` before considering a change complete** (see below).
4. **Preserve the `Signed-off-by` line.** It is a legal attestation of the right
   to redistribute. Never add, fabricate, or alter one on someone's behalf.
5. **Don't edit binary firmware files.** Agents add, move, link, or remove
   blobs and document them; they do not modify blob contents.

## The most common task: adding or updating a firmware file

1. Place the blob(s) in the appropriate vendor/driver subdirectory (e.g.
   `qcom/`, `cirrus/`, `intel/`). Match the directory convention of similar
   existing files.
2. Add or update an entry in the directory's `<dir>/WHENCE.json` sub-manifest
   (or root `WHENCE.json` for root-level files; see "`WHENCE.json` format"
   below) declaring the file and its license. If you add a new top-level vendor
   directory, register it under `directories` in root `WHENCE.json` with its
   `architectures` array (default `["all"]`) and `"whence": "<dir>/WHENCE.json"`.
   Group related files under an existing driver entry when one already exists.
3. If the firmware needs a new license, the license text **must** go in the
   `LICENSES/` directory. Prefer `LICENSES/LICENSE.<vendor>` for new files
   (`LICENSES/LICENCE.<vendor>` also exists in the tree and is still accepted,
   but new files should use the `LICENSE.<vendor>` spelling). Reference it from
   `WHENCE.json` in `license.files` (using the bare filename, e.g.
   `["LICENSE.<vendor>"]`), `license.text`, and `license.spdx`
   (`"LicenseRef-LICENSE.<vendor>"`); `check_whence.py` resolves it under
   `LICENSES/`. The license text must meet the criteria in
   [LICENSE-CRITERIA.md](LICENSE-CRITERIA.md) section 3; new license texts
   require maintainer review (see section 5).
4. Run `make check`.
5. Commit with a `Signed-off-by` from someone authoritative on the license,
   and — if an agent helped produce the change — a trailer noting AI
   involvement (e.g. `Assisted-by:`). See "Commit conventions".

## `WHENCE.json` format

The root `WHENCE.json` and per-directory `<dir>/WHENCE.json` sub-manifests
conform to JSON Schema Draft 2020-12 in `whence.schema.json` and are validated
and merged by `check_whence.py`. Optional `notes` strings are allowed on every
object type (manifest root, directory, entry, section, file, link, and license)
since strict JSON does not support comments. Top-level keys:

- `$schema` — `"./whence.schema.json"` (or `"../whence.schema.json"` in a
  per-directory sub-manifest)
- `schema_version` — `2`
- `notes` (optional) — manifest-level notes
- `directories` (required in root `WHENCE.json`) — object mapping normalized
  relative directory paths (e.g. `"qcom"`, `"amd-ucode"`, or nested
  `"qcom/sdm845"`) to directory metadata:
  - `architectures` (required) — array of host CPU architectures: either
    `["all"]` or a non-empty unique subset of the Linux kernel supported
    architectures defined in `whence.schema.json` (e.g. `i386`, `x86_64`,
    `arm`, `aarch64`, `ppc64`, `ppc64le`, `powernv`, `riscv64`, `s390x`,
    `loongarch64`, `m68k`, etc.).
  - `whence` (optional) — relative path to a per-directory sub-manifest inside
    that directory (e.g. `"amdgpu/WHENCE.json"`). `check_whence.py` loads and
    validates every referenced sub-manifest automatically and can reconstruct a
    single merged `WHENCE.json` via `--generate <output>`.
  - Optional: `vendor`, `subsystem` (from the canonical enum in
    `whence.schema.json`), `notes`.
- `entries` — ordered array of driver entries (root-level entries live in root
  `WHENCE.json`; directory entries live in `<dir>/WHENCE.json`):
  - `driver` (required) — driver name or hardware family identifier.
  - `description` (optional) — human-readable description.
  - Optional metadata: `vendor`, `subsystem`, `upstream_url`, `notes`.
  - `sections` (required, non-empty) — license-scoped sections, each with:
    - `files` — array of firmware file objects:
      - `path` (required) — clean unescaped relative path (no backslash or
        quote escaping needed for spaces).
      - `raw` (optional boolean) — `true` for verbatim files that must not be
        compressed (former `RawFile`).
      - `architectures` (optional) — per-file host architecture override. When
        omitted, a file inherits from the most-specific matching ancestor
        directory in `directories` (falling back to `["all"]`).
      - Optional metadata: `version`, `info`, `origin`, `md5sum`,
        `min_kernel`, `deprecated`, `notes`.
    - `links` — array of symlink objects (`path`, relative `target`, optional
      `architectures` override, `deprecated`, `notes`). Links without an
      explicit `architectures` override inherit from their resolved target;
      explicit overrides must be a subset of the target's architectures.
    - `sources` — array of source file paths or source directories ending in
      `/` (e.g. `"keyspan_pda/keyspan_pda.S"`, `"cis/"`).
    - `license` (required) — object with `text` (required), `files` (optional
      array of bare filenames in `LICENSES/`), `spdx` (optional SPDX
      expression), and `notes` (optional).
    - `notes` (optional) — section-level remarks or provenance notes.

Study a few existing entries in `WHENCE.json` before adding a new one —
matching an existing pattern is the safest approach.

## Validation: `make check`

Run **`make check`** before considering any change complete. It runs
`pre-commit run --all-files` — the same gate CI enforces — covering JSON
syntax, `WHENCE.json`↔`whence.schema.json`↔tree checks, plus shell, Python,
and Markdown linting. **Treat `make check` as the single source of truth;
don't invoke the individual checkers directly**, so the rule set can grow
without this doc going stale.

If `pre-commit` isn't installed: `pip install pre-commit`.

Note: the `WHENCE.json` check reads `git ls-files`, so **stage new files
(`git add`) before running `make check`** — otherwise they're invisible to the
check and it reports a phantom mismatch.

## Commit conventions

- Subject line style: `<vendor/area>: <imperative summary>`, e.g.
  `qcom: Update DSP firmware for qcs8300 platform` or
  `cirrus: cs35l56: Add firmware for Cirrus Amps for a Dell laptop`.
- A **`Signed-off-by:`** line is **mandatory** and must come from someone with
  authority over the firmware's licensing (typically from within the owning
  company). CI (`ci-fairy check-commits --signed-off-by`) rejects commits
  without it. Do not add one yourself — ask the user.
- **Include a firmware changelog in the commit message where possible** — what
  changed in this firmware revision (fixes, new device support, version bumps).
  For binary blobs the commit message is often the only human-readable record
  of the change, so capture whatever the vendor provides.
- If an AI agent assisted in producing the commit, record it with a trailer
  such as `Assisted-by: <tool/model>` (an equivalent `Co-developed-by:` /
  `Co-Authored-By:` is fine). The exact tag isn't critical; surfacing that AI
  was involved is.
- Never include a `CONFIDENTIALITY STATEMENT` anywhere in the commit or MR;
  per README that causes the firmware to be rejected outright.
- New work goes on a branch and is submitted as a GitLab MR, an emailed git
  binary diff, or a pull request to `linux-firmware@kernel.org`.

## Repository tooling (don't reinvent these)

- `copy-firmware.sh` — installs firmware to a destdir per `WHENCE.json` (used
  by `make install` / `install-xz` / `install-zst`). Supports optional
  compression, `-p <path>`, and `-a <arch>` / `ARCH=<arch>` host architecture
  filtering.
- `dedup-firmware.sh` — replaces duplicate installed files with symlinks
  (`make dedup`).
- `build_packages.py` — builds `.deb`/`.rpm` (`make deb` / `make rpm`);
  templates in `contrib/templates/`.
- `check_whence.py --list-licenses` — prints the SPDX identifier and the
  `LICENSES/` files `WHENCE.json` gives for every firmware file, one
  tab-separated line per file, for packagers that split the tree.
- `check_whence.py --list-arches` — prints every firmware file and its
  resolved host architectures, one tab-separated line per file.
- `check_whence.py --generate <output>` — reconstructs a standalone merged
  `WHENCE.json` combining root `WHENCE.json` and all per-directory
  `<dir>/WHENCE.json` sub-manifests (used by `make dist` and
  `build_packages.py`).
- `make dist` — builds a release tarball.
- `contrib/process_linux_firmware.py` — maintainer-side processing helper.

## Things to leave alone unless explicitly asked

- The `known_files` / `executable_files` allowlists inside `check_whence.py`:
  only touch them when you are genuinely adding a new top-level tooling file,
  and understand you're changing the validator itself.
- License text files (`LICENSE.*` / `LICENCE.*`): treat as authoritative legal
  text. Add new ones when a new license is needed; don't reword existing ones.
