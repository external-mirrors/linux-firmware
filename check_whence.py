#!/usr/bin/env python3

import argparse
import json
import os
import re
import stat
import sys

MANIFEST_PATH = "WHENCE.json"
SCHEMA_PATH = "whence.schema.json"
SPECIFIC_ARCHES = (
    "alpha",
    "arc",
    "arm",
    "aarch64",
    "csky",
    "hexagon",
    "i386",
    "loongarch32",
    "loongarch64",
    "m68k",
    "microblaze",
    "mips",
    "mipsel",
    "mips64",
    "mips64el",
    "nios2",
    "openrisc",
    "parisc",
    "parisc64",
    "ppc",
    "ppc64",
    "ppc64le",
    "powernv",
    "riscv32",
    "riscv64",
    "s390",
    "s390x",
    "sh",
    "sparc",
    "sparc64",
    "um",
    "x86_64",
    "xtensa",
)
VALID_ARCHES = ("all",) + SPECIFIC_ARCHES
VALID_SUBSYSTEMS = (
    "accel",
    "audio",
    "bluetooth",
    "comedi",
    "crypto",
    "dma",
    "gpu",
    "hid",
    "ieee802154",
    "iio",
    "infiniband",
    "media",
    "misc",
    "net",
    "pci",
    "phy",
    "platform",
    "serial",
    "soc",
    "storage",
    "ucode",
    "usb",
    "wireless",
    "wwan",
)

REL_PATH_RE = re.compile(
    r"^(?!/)(?!\.$)(?!.*//)(?!.*(?:^|/)\.\.(?:/|$))(?!.*[\t\r\n]).*[^/]$"
)
SOURCE_PATH_RE = re.compile(r"^(?!/)(?!.*(?:^|/)\.\.(?:/|$))(?!.*[\t\r\n]).+$")
LINK_TARGET_RE = re.compile(r"^(?!/)(?!.*[\t\r\n]).+$")
LICENSE_FILE_RE = re.compile(r"^[^/\t\r\n]+$")


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _check_nonempty_str(val, ctx, errors):
    if not isinstance(val, str) or not val:
        errors.append("%s must be a non-empty string" % ctx)
        return False
    return True


def _check_arch_list(val, ctx, errors):
    if not isinstance(val, list) or not val:
        errors.append("%s must be a non-empty array" % ctx)
        return
    seen = set()
    for item in val:
        if not isinstance(item, str) or item not in VALID_ARCHES:
            errors.append(
                "%s contains invalid architecture %r (expected one of %s)"
                % (ctx, item, ", ".join(VALID_ARCHES))
            )
            continue
        if item in seen:
            errors.append("%s contains duplicate architecture %r" % (ctx, item))
        seen.add(item)
    if "all" in seen and len(val) > 1:
        errors.append('%s cannot combine "all" with specific architectures' % ctx)


def _check_subsystem(val, ctx, errors):
    if not isinstance(val, str) or val not in VALID_SUBSYSTEMS:
        errors.append(
            "%s has invalid subsystem %r (expected one of %s)"
            % (ctx, val, ", ".join(VALID_SUBSYSTEMS))
        )


def _check_allowed_keys(obj, allowed, required, ctx, errors):
    if not isinstance(obj, dict):
        errors.append("%s must be an object" % ctx)
        return False
    for key in required:
        if key not in obj:
            errors.append("%s is missing required field %r" % (ctx, key))
    for key in obj:
        if key not in allowed:
            errors.append("%s has unknown field %r" % (ctx, key))
    return True


def _get_jsonschema_validator(schema_path):
    if not schema_path or not os.path.exists(schema_path):
        return None
    try:
        from jsonschema import Draft202012Validator

        return Draft202012Validator(load_json(schema_path))
    except ImportError:
        return None


def validate_schema(data, is_root=True, validator=None):
    errors = []
    required_root = (
        {"schema_version", "directories"} if is_root else {"schema_version", "entries"}
    )
    if not _check_allowed_keys(
        data,
        {"$schema", "schema_version", "notes", "directories", "entries"},
        required_root,
        "root",
        errors,
    ):
        return errors

    if "$schema" in data and not isinstance(data["$schema"], str):
        errors.append("root.$schema must be a string")

    if "notes" in data:
        _check_nonempty_str(data["notes"], "root.notes", errors)

    sv = data.get("schema_version")
    if isinstance(sv, bool) or sv != 2:
        errors.append("root.schema_version must be 2")

    if "directories" in data:
        directories = data["directories"]
        if not isinstance(directories, dict):
            errors.append("root.directories must be an object")
        else:
            for dirname, dobj in directories.items():
                ctx = "directories[%r]" % dirname
                if not isinstance(dirname, str) or not REL_PATH_RE.match(dirname):
                    errors.append("%s has invalid directory key" % ctx)
                if not _check_allowed_keys(
                    dobj,
                    {"architectures", "whence", "vendor", "subsystem", "notes"},
                    {"architectures"},
                    ctx,
                    errors,
                ):
                    continue
                if "architectures" in dobj:
                    _check_arch_list(
                        dobj["architectures"], ctx + ".architectures", errors
                    )
                if "whence" in dobj:
                    wpath = dobj["whence"]
                    if not isinstance(wpath, str) or not REL_PATH_RE.match(wpath):
                        errors.append("%s.whence has invalid path %r" % (ctx, wpath))
                    elif isinstance(dirname, str) and not wpath.startswith(
                        dirname + "/"
                    ):
                        errors.append(
                            "%s.whence (%r) must reside inside %s/"
                            % (ctx, wpath, dirname)
                        )
                if "subsystem" in dobj:
                    _check_subsystem(dobj["subsystem"], ctx + ".subsystem", errors)
                for opt in ("vendor", "notes"):
                    if opt in dobj:
                        _check_nonempty_str(dobj[opt], "%s.%s" % (ctx, opt), errors)

    if "entries" in data:
        entries = data["entries"]
        if not isinstance(entries, list) or (not is_root and not entries):
            errors.append(
                "root.entries must be %s"
                % ("an array" if is_root else "a non-empty array")
            )
        else:
            for eidx, entry in enumerate(entries):
                ectx = "entries[%d]" % eidx
                if not _check_allowed_keys(
                    entry,
                    {
                        "driver",
                        "description",
                        "vendor",
                        "subsystem",
                        "upstream_url",
                        "notes",
                        "sections",
                    },
                    {"driver", "sections"},
                    ectx,
                    errors,
                ):
                    continue
                if "driver" in entry:
                    _check_nonempty_str(entry["driver"], ectx + ".driver", errors)
                if "subsystem" in entry:
                    _check_subsystem(entry["subsystem"], ectx + ".subsystem", errors)
                for opt in ("description", "vendor", "upstream_url", "notes"):
                    if opt in entry:
                        _check_nonempty_str(entry[opt], "%s.%s" % (ectx, opt), errors)

                sections = entry.get("sections")
                if not isinstance(sections, list) or not sections:
                    errors.append("%s.sections must be a non-empty array" % ectx)
                    continue

                for sidx, sec in enumerate(sections):
                    sctx = "%s.sections[%d]" % (ectx, sidx)
                    if not _check_allowed_keys(
                        sec,
                        {"files", "links", "sources", "license", "notes"},
                        {"license"},
                        sctx,
                        errors,
                    ):
                        continue
                    if "notes" in sec:
                        _check_nonempty_str(sec["notes"], sctx + ".notes", errors)

                    lic = sec.get("license")
                    lctx = sctx + ".license"
                    if _check_allowed_keys(
                        lic,
                        {"text", "files", "spdx", "notes"},
                        {"text"},
                        lctx,
                        errors,
                    ):
                        if "text" in lic:
                            _check_nonempty_str(lic["text"], lctx + ".text", errors)
                        if "spdx" in lic:
                            _check_nonempty_str(lic["spdx"], lctx + ".spdx", errors)
                        if "notes" in lic:
                            _check_nonempty_str(lic["notes"], lctx + ".notes", errors)
                        if "files" in lic:
                            lfiles = lic["files"]
                            if not isinstance(lfiles, list):
                                errors.append("%s.files must be an array" % lctx)
                            else:
                                seen_lf = set()
                                for lf in lfiles:
                                    if not isinstance(
                                        lf, str
                                    ) or not LICENSE_FILE_RE.match(lf):
                                        errors.append(
                                            "%s.files has invalid license filename %r"
                                            % (lctx, lf)
                                        )
                                    elif lf in seen_lf:
                                        errors.append(
                                            "%s.files has duplicate entry %r"
                                            % (lctx, lf)
                                        )
                                    seen_lf.add(lf)

                    if "files" in sec:
                        if not isinstance(sec["files"], list):
                            errors.append("%s.files must be an array" % sctx)
                        else:
                            for fidx, fobj in enumerate(sec["files"]):
                                fctx = "%s.files[%d]" % (sctx, fidx)
                                if not _check_allowed_keys(
                                    fobj,
                                    {
                                        "path",
                                        "raw",
                                        "architectures",
                                        "version",
                                        "info",
                                        "origin",
                                        "md5sum",
                                        "min_kernel",
                                        "deprecated",
                                        "notes",
                                    },
                                    {"path"},
                                    fctx,
                                    errors,
                                ):
                                    continue
                                if "path" in fobj:
                                    if not isinstance(
                                        fobj["path"], str
                                    ) or not REL_PATH_RE.match(fobj["path"]):
                                        errors.append(
                                            "%s.path has invalid path %r"
                                            % (fctx, fobj["path"])
                                        )
                                for bkey in ("raw", "deprecated"):
                                    if bkey in fobj and not isinstance(
                                        fobj[bkey], bool
                                    ):
                                        errors.append(
                                            "%s.%s must be a boolean" % (fctx, bkey)
                                        )
                                if "architectures" in fobj:
                                    _check_arch_list(
                                        fobj["architectures"],
                                        fctx + ".architectures",
                                        errors,
                                    )
                                for skey in (
                                    "version",
                                    "info",
                                    "origin",
                                    "md5sum",
                                    "min_kernel",
                                    "notes",
                                ):
                                    if skey in fobj:
                                        _check_nonempty_str(
                                            fobj[skey], "%s.%s" % (fctx, skey), errors
                                        )

                    if "links" in sec:
                        if not isinstance(sec["links"], list):
                            errors.append("%s.links must be an array" % sctx)
                        else:
                            for lidx, lobj in enumerate(sec["links"]):
                                lnctx = "%s.links[%d]" % (sctx, lidx)
                                if not _check_allowed_keys(
                                    lobj,
                                    {
                                        "path",
                                        "target",
                                        "architectures",
                                        "deprecated",
                                        "notes",
                                    },
                                    {"path", "target"},
                                    lnctx,
                                    errors,
                                ):
                                    continue
                                if "path" in lobj:
                                    if not isinstance(
                                        lobj["path"], str
                                    ) or not REL_PATH_RE.match(lobj["path"]):
                                        errors.append(
                                            "%s.path has invalid path %r"
                                            % (lnctx, lobj["path"])
                                        )
                                if "target" in lobj:
                                    if not isinstance(
                                        lobj["target"], str
                                    ) or not LINK_TARGET_RE.match(lobj["target"]):
                                        errors.append(
                                            "%s.target has invalid target %r"
                                            % (lnctx, lobj["target"])
                                        )
                                if "architectures" in lobj:
                                    _check_arch_list(
                                        lobj["architectures"],
                                        lnctx + ".architectures",
                                        errors,
                                    )
                                if "deprecated" in lobj and not isinstance(
                                    lobj["deprecated"], bool
                                ):
                                    errors.append(
                                        "%s.deprecated must be a boolean" % lnctx
                                    )
                                if "notes" in lobj:
                                    _check_nonempty_str(
                                        lobj["notes"], lnctx + ".notes", errors
                                    )

                    if "sources" in sec:
                        if not isinstance(sec["sources"], list):
                            errors.append("%s.sources must be an array" % sctx)
                        else:
                            seen_src = set()
                            for src in sec["sources"]:
                                if not isinstance(src, str) or not SOURCE_PATH_RE.match(
                                    src
                                ):
                                    errors.append(
                                        "%s.sources has invalid source path %r"
                                        % (sctx, src)
                                    )
                                elif src in seen_src:
                                    errors.append(
                                        "%s.sources has duplicate entry %r"
                                        % (sctx, src)
                                    )
                                seen_src.add(src)

    if not errors and validator is not None:
        for err in validator.iter_errors(data):
            loc = ".".join(str(p) for p in err.path) or "root"
            errors.append("schema(%s): %s" % (loc, err.message))

    return errors


def load_full_manifest(manifest_path=MANIFEST_PATH, schema_path=None, validate=False):
    """Load root WHENCE.json and merge any per-directory `whence` sub-manifests.

    Returns (merged_data, sub_manifest_paths, errors).
    """
    errors = []
    sub_manifest_paths = []
    validator = _get_jsonschema_validator(schema_path) if validate else None

    try:
        root_data = load_json(manifest_path)
    except (OSError, json.JSONDecodeError) as exc:
        return None, [], ["failed to load %s: %s" % (manifest_path, exc)]

    if validate:
        for err in validate_schema(root_data, is_root=True, validator=validator):
            errors.append("%s: %s" % (manifest_path, err))
        if errors:
            return None, [], errors

    base_dir = os.path.dirname(manifest_path)
    merged_dirs = {}
    merged_entries = list(root_data.get("entries", []))
    seen_whence = set()

    # Queue of (dirname, dobj) to support nested directory sub-manifests cleanly
    pending_dirs = list(root_data.get("directories", {}).items())
    idx = 0
    while idx < len(pending_dirs):
        dirname, dobj = pending_dirs[idx]
        idx += 1

        clean_dobj = {k: v for k, v in dobj.items() if k != "whence"}
        merged_dirs[dirname] = clean_dobj

        wpath = dobj.get("whence")
        if not wpath:
            continue

        if wpath in seen_whence:
            errors.append(
                "%s: sub-manifest %r referenced multiple times" % (manifest_path, wpath)
            )
            continue
        seen_whence.add(wpath)
        sub_manifest_paths.append(wpath)

        disk_path = os.path.join(base_dir, wpath) if base_dir else wpath
        try:
            sub_data = load_json(disk_path)
        except (OSError, json.JSONDecodeError) as exc:
            errors.append("failed to load sub-manifest %s: %s" % (wpath, exc))
            continue

        if validate:
            sub_errs = validate_schema(sub_data, is_root=False, validator=validator)
            if sub_errs:
                for err in sub_errs:
                    errors.append("%s: %s" % (wpath, err))
                continue

        merged_entries.extend(sub_data.get("entries", []))

        for sub_dir, sub_dobj in sub_data.get("directories", {}).items():
            if sub_dir in merged_dirs:
                errors.append(
                    "%s: duplicate directory entry %r already defined"
                    % (wpath, sub_dir)
                )
                continue
            pending_dirs.append((sub_dir, sub_dobj))

    if errors:
        return None, sub_manifest_paths, errors

    merged = {
        "$schema": root_data.get("$schema", "./" + SCHEMA_PATH),
        "schema_version": root_data.get("schema_version", 2),
    }
    if "notes" in root_data:
        merged["notes"] = root_data["notes"]
    merged["directories"] = {k: merged_dirs[k] for k in sorted(merged_dirs)}
    merged["entries"] = merged_entries

    if not merged_entries:
        errors.append("%s: manifest contains no firmware entries" % manifest_path)
        return None, sub_manifest_paths, errors

    if validate and validator is not None:
        for err in validator.iter_errors(merged):
            loc = ".".join(str(p) for p in err.path) or "root"
            errors.append("merged schema(%s): %s" % (loc, err.message))
        if errors:
            return None, sub_manifest_paths, errors

    return merged, sub_manifest_paths, []


def iter_sections(data):
    for entry in data.get("entries", []):
        for section in entry.get("sections", []):
            yield entry, section


def resolve_file_arches(file_obj, directories):
    if "architectures" in file_obj:
        return tuple(file_obj["architectures"])
    dirname = os.path.dirname(file_obj["path"])
    while dirname:
        if dirname in directories:
            return tuple(directories[dirname]["architectures"])
        dirname = os.path.dirname(dirname)
    return ("all",)


def resolve_link_target(link_path, target):
    return os.path.normpath(os.path.join(os.path.dirname(link_path), target))


def resolve_target_arches(resolved_target, file_arches_map, directories):
    if resolved_target in file_arches_map:
        return file_arches_map[resolved_target]

    prefix = resolved_target + "/"
    collected = set()
    found_any = False
    for path, arches in file_arches_map.items():
        if path.startswith(prefix):
            found_any = True
            if "all" in arches:
                return ("all",)
            collected.update(arches)
    if found_any:
        return tuple(a for a in SPECIFIC_ARCHES if a in collected)

    dirname = resolved_target
    while dirname:
        if dirname in directories:
            return tuple(directories[dirname]["architectures"])
        dirname = os.path.dirname(dirname)
    return ("all",)


def resolve_link_arches(link_obj, file_arches_map, directories):
    if "architectures" in link_obj:
        return tuple(link_obj["architectures"])
    resolved_target = resolve_link_target(link_obj["path"], link_obj["target"])
    return resolve_target_arches(resolved_target, file_arches_map, directories)


def arch_matches(effective_arches, requested_arch):
    if not requested_arch or requested_arch == "all":
        return True
    return "all" in effective_arches or requested_arch in effective_arches


def arches_is_subset(sub_arches, sup_arches):
    if "all" in sup_arches:
        return True
    if "all" in sub_arches:
        return False
    return set(sub_arches).issubset(set(sup_arches))


def build_file_arches_map(data):
    directories = data.get("directories", {})
    file_arches = {}
    for _, sec in iter_sections(data):
        for fobj in sec.get("files", []):
            file_arches[fobj["path"]] = resolve_file_arches(fobj, directories)
    return file_arches


def list_whence(data):
    for _, sec in iter_sections(data):
        for fobj in sec.get("files", []):
            yield fobj["path"]
        for src in sec.get("sources", []):
            yield src
        for lfile in sec["license"].get("files", []):
            yield "LICENSES/" + lfile


def list_whence_files(data):
    for _, sec in iter_sections(data):
        for fobj in sec.get("files", []):
            yield fobj["path"]


def list_whence_license_refs(data):
    for _, sec in iter_sections(data):
        spdx = sec["license"].get("spdx", "")
        if spdx:
            for name in re.findall(r"LicenseRef-[^\s()]*", spdx):
                yield name


def list_whence_licenses(data):
    """Yield (file, SPDX identifier, licence files) for every firmware file."""
    for _, sec in iter_sections(data):
        spdx = sec["license"].get("spdx", "")
        licences = ["LICENSES/" + lf for lf in sec["license"].get("files", [])]
        for fobj in sec.get("files", []):
            yield (fobj["path"], spdx, licences)


def list_links_list(data):
    for _, sec in iter_sections(data):
        for lobj in sec.get("links", []):
            linkname = lobj["path"]
            target = resolve_link_target(linkname, lobj["target"])
            yield (linkname, target)


def list_git():
    git_files = os.popen("git ls-files")
    for line in git_files:
        yield line.rstrip("\n")

    if git_files.close():
        sys.stderr.write("W: git file listing failed, skipping some validation\n")


def main(manifest_path=MANIFEST_PATH, schema_path=SCHEMA_PATH):
    ret = 0
    data, sub_manifests, load_errors = load_full_manifest(
        manifest_path=manifest_path, schema_path=schema_path, validate=True
    )
    if load_errors:
        for err in load_errors:
            sys.stderr.write("E: %s\n" % err)
        return 1

    whence_list = list(list_whence(data))
    whence_files = list(list_whence_files(data))
    links_list = list(list_links_list(data))
    whence_links = [link[0] for link in links_list]
    directories = data.get("directories", {})
    file_arches_map = build_file_arches_map(data)

    known_files = (
        set(name for name in whence_list if not name.endswith("/"))
        | set(sub_manifests)
        | set(
            [
                "AGENTS.md",
                "LICENSE-CRITERIA.md",
                ".codespell.cfg",
                ".editorconfig",
                ".gitignore",
                ".gitlab-ci.yml",
                ".pre-commit-config.yaml",
                "Dockerfile",
                "Makefile",
                "LICENSE",
                "README.md",
                "WHENCE.json",
                "whence.schema.json",
                "build_packages.py",
                "check_whence.py",
                "contrib/process_linux_firmware.py",
                "contrib/get_amdgpu_fw_version.py",
                "contrib/amdgpu_fw_version_diff.py",
                "contrib/fw_helpers.py",
                "contrib/get_qcom_fw_version.py",
                "contrib/qcom_fw_version_diff.py",
                "contrib/templates/debian.changelog",
                "contrib/templates/debian.control",
                "contrib/templates/debian.copyright",
                "contrib/templates/rpm.spec",
                "copy-firmware.sh",
                "dedup-firmware.sh",
            ]
        )
    )
    known_prefixes = set(name for name in whence_list if name.endswith("/"))
    git_files = set(list_git())
    executable_files = set(
        [
            "build_packages.py",
            "carl9170fw/genapi.sh",
            "carl9170fw/autogen.sh",
            "check_whence.py",
            "contrib/process_linux_firmware.py",
            "contrib/get_amdgpu_fw_version.py",
            "contrib/amdgpu_fw_version_diff.py",
            "contrib/get_qcom_fw_version.py",
            "contrib/qcom_fw_version_diff.py",
            "copy-firmware.sh",
            "dedup-firmware.sh",
        ]
    )

    for name in set(name for name in whence_files if name.endswith("/")):
        sys.stderr.write(
            "E: %s listed in %s as file, but is directory\n" % (name, manifest_path)
        )
        ret = 1

    seen_files = set()
    dup_files = set()
    for name in whence_files:
        if name in seen_files:
            dup_files.add(name)
        seen_files.add(name)
    for name in sorted(dup_files):
        sys.stderr.write("E: %s listed in %s twice\n" % (name, manifest_path))
        ret = 1

    seen_links = set()
    dup_links = set()
    for name in whence_links:
        if name in seen_links:
            dup_links.add(name)
        seen_links.add(name)
    for name in sorted(dup_links):
        sys.stderr.write("E: %s listed in %s twice\n" % (name, manifest_path))
        ret = 1

    for name in sorted(set(list_whence_license_refs(data))):
        if not re.fullmatch(r"LicenseRef-[A-Za-z0-9.-]+", name):
            sys.stderr.write("E: %s is not a valid SPDX identifier\n" % name)
            ret = 1
        elif git_files and "LICENSES/" + name[len("LicenseRef-") :] not in git_files:
            sys.stderr.write("E: %s names no file in LICENSES/\n" % name)
            ret = 1

    for name in sorted(set(file for file in whence_files if os.path.islink(file))):
        sys.stderr.write(
            "E: %s listed in %s as file, but is a symlink\n" % (name, manifest_path)
        )
        ret = 1

    for name in sorted(set(link[0] for link in links_list if os.path.islink(link[0]))):
        sys.stderr.write(
            "E: %s listed in %s as link, is in tree\n" % (name, manifest_path)
        )
        ret = 1

    invalid_targets = set(link[0] for link in links_list)
    for link, target in sorted(links_list):
        if target in invalid_targets:
            sys.stderr.write(
                "E: target %s of link %s is also a link\n" % (target, link)
            )
            ret = 1

    for name in sorted(list(known_files - git_files) if len(git_files) else list()):
        sys.stderr.write("E: %s listed in %s does not exist\n" % (name, manifest_path))
        ret = 1

    # A link can point to a file...
    valid_targets = set(git_files)
    valid_dirs = set()

    # ... or to a directory
    for target in set(valid_targets):
        dirname = target
        while True:
            dirname = os.path.dirname(dirname)
            if dirname == "":
                break
            valid_targets.add(dirname)
            valid_dirs.add(dirname)

    for dirname in sorted(directories):
        if dirname == "LICENSES" or dirname.startswith("LICENSES/"):
            sys.stderr.write(
                "E: directory %s in %s cannot be under LICENSES/\n"
                % (dirname, manifest_path)
            )
            ret = 1
        elif git_files and dirname not in valid_dirs:
            sys.stderr.write(
                "E: directory %s in %s does not exist in tree\n"
                % (dirname, manifest_path)
            )
            ret = 1

    for link, target in sorted(links_list if len(git_files) else list()):
        if target not in valid_targets:
            sys.stderr.write(
                "E: target %s of link %s in %s does not exist\n"
                % (target, link, manifest_path)
            )
            ret = 1

    # Validate explicit link architecture overrides are subsets of their targets
    for _, sec in iter_sections(data):
        for lobj in sec.get("links", []):
            if "architectures" in lobj:
                resolved_target = resolve_link_target(lobj["path"], lobj["target"])
                target_arches = resolve_target_arches(
                    resolved_target, file_arches_map, directories
                )
                link_arches = tuple(lobj["architectures"])
                if not arches_is_subset(link_arches, target_arches):
                    sys.stderr.write(
                        "E: link %s architectures %s exceed target %s architectures %s\n"
                        % (
                            lobj["path"],
                            list(link_arches),
                            resolved_target,
                            list(target_arches),
                        )
                    )
                    ret = 1

    for name in sorted(list(git_files - known_files)):
        # Ignore subdirectory changelogs and GPG detached signatures
        if name.endswith("/ChangeLog") or (
            name.endswith(".asc") and name[:-4] in known_files
        ):
            continue

        # Sub-manifests must always be explicitly referenced via directories.<dir>.whence
        if name.endswith("/WHENCE.json"):
            sys.stderr.write(
                "E: %s is not referenced via directories.<dir>.whence in %s\n"
                % (name, manifest_path)
            )
            ret = 1
            continue

        # Ignore unknown files in known directories
        for prefix in known_prefixes:
            if name.startswith(prefix):
                break
        else:
            sys.stderr.write("E: %s not listed in %s\n" % (name, manifest_path))
            ret = 1

    for name in sorted(list(executable_files)):
        mode = os.stat(name).st_mode
        if not (mode & stat.S_IXUSR and mode & stat.S_IXGRP and mode & stat.S_IXOTH):
            sys.stderr.write("E: %s is missing execute bit\n" % name)
            ret = 1

    for name in sorted(list(git_files - executable_files)):
        mode = os.stat(name).st_mode
        if stat.S_ISDIR(mode):
            if not (
                mode & stat.S_IXUSR and mode & stat.S_IXGRP and mode & stat.S_IXOTH
            ):
                sys.stderr.write("E: %s is missing execute bit\n" % name)
                ret = 1
        elif stat.S_ISREG(mode):
            if mode & stat.S_IXUSR or mode & stat.S_IXGRP or mode & stat.S_IXOTH:
                sys.stderr.write("E: %s incorrectly has execute bit\n" % name)
                ret = 1
        else:
            sys.stderr.write("E: %s is neither a directory nor regular file\n" % name)
            ret = 1

    return ret


def _load_or_fail(manifest_path):
    data, _, errors = load_full_manifest(manifest_path=manifest_path, validate=False)
    if errors:
        for err in errors:
            sys.stderr.write("E: %s\n" % err)
        return None
    return data


def list_licenses(manifest_path=MANIFEST_PATH):
    data = _load_or_fail(manifest_path)
    if data is None:
        return 1
    for name, spdx, licences in list_whence_licenses(data):
        sys.stdout.write("%s\t%s\t%s\n" % (name, spdx, " ".join(licences)))
    return 0


def list_install(manifest_path=MANIFEST_PATH, prefix="", arch="all"):
    if arch not in VALID_ARCHES:
        sys.stderr.write(
            "E: invalid architecture %r (expected one of %s)\n"
            % (arch, ", ".join(VALID_ARCHES))
        )
        return 1

    data = _load_or_fail(manifest_path)
    if data is None:
        return 1
    directories = data.get("directories", {})
    file_arches_map = build_file_arches_map(data)
    prefix = prefix.lstrip("/")

    matched_prefix = False
    file_rows = []
    link_rows = []

    for _, sec in iter_sections(data):
        for fobj in sec.get("files", []):
            path = fobj["path"]
            if prefix and not path.startswith(prefix):
                continue
            matched_prefix = True
            if arch_matches(file_arches_map[path], arch):
                kind = "RawFile" if fobj.get("raw") else "File"
                file_rows.append("%s\t%s\n" % (kind, path))

        for lobj in sec.get("links", []):
            path = lobj["path"]
            if prefix and not path.startswith(prefix):
                continue
            matched_prefix = True
            eff_arches = resolve_link_arches(lobj, file_arches_map, directories)
            if arch_matches(eff_arches, arch):
                link_rows.append("Link\t%s\t%s\n" % (path, lobj["target"]))

    if prefix and not matched_prefix:
        sys.stderr.write(
            'E: no files or links in %s start with "%s"\n' % (manifest_path, prefix)
        )
        return 1

    for row in file_rows:
        sys.stdout.write(row)
    for row in link_rows:
        sys.stdout.write(row)
    return 0


def list_arches(manifest_path=MANIFEST_PATH, prefix="", arch="all"):
    if arch not in VALID_ARCHES:
        sys.stderr.write(
            "E: invalid architecture %r (expected one of %s)\n"
            % (arch, ", ".join(VALID_ARCHES))
        )
        return 1

    data = _load_or_fail(manifest_path)
    if data is None:
        return 1
    file_arches_map = build_file_arches_map(data)
    prefix = prefix.lstrip("/")

    for _, sec in iter_sections(data):
        for fobj in sec.get("files", []):
            path = fobj["path"]
            if prefix and not path.startswith(prefix):
                continue
            arches = file_arches_map[path]
            if arch_matches(arches, arch):
                sys.stdout.write("%s\t%s\n" % (path, ",".join(arches)))
    return 0


def generate_merged(output_path, manifest_path=MANIFEST_PATH, schema_path=SCHEMA_PATH):
    data, _, errors = load_full_manifest(
        manifest_path=manifest_path, schema_path=schema_path, validate=True
    )
    if errors:
        for err in errors:
            sys.stderr.write("E: %s\n" % err)
        return 1

    rendered = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if output_path == "-":
        sys.stdout.write(rendered)
    else:
        parent = os.path.dirname(output_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as out:
            out.write(rendered)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check WHENCE.json against the tree")
    parser.add_argument(
        "--manifest",
        default=MANIFEST_PATH,
        help="path to root WHENCE.json manifest (default: %s)" % MANIFEST_PATH,
    )
    parser.add_argument(
        "--schema",
        default=SCHEMA_PATH,
        help="path to JSON Schema file (default: %s)" % SCHEMA_PATH,
    )
    parser.add_argument(
        "--list-licenses",
        action="store_true",
        help="print file, SPDX identifier and licence files of every "
        "firmware entry, tab separated, instead of checking",
    )
    parser.add_argument(
        "--list-install",
        action="store_true",
        help="print tab-separated install manifest (File/RawFile/Link) for copy-firmware.sh",
    )
    parser.add_argument(
        "--list-arches",
        action="store_true",
        help="print file and resolved host architectures, tab separated",
    )
    parser.add_argument(
        "--generate",
        metavar="OUTPUT",
        help="reconstruct a standalone merged WHENCE.json at OUTPUT (or '-' for stdout)",
    )
    parser.add_argument(
        "--prefix",
        default="",
        help="filter --list-install or --list-arches to paths starting with PREFIX",
    )
    parser.add_argument(
        "--arch",
        default="all",
        help="filter --list-install or --list-arches to host architecture "
        "(one of: %s; default: all)" % ", ".join(VALID_ARCHES),
    )
    parser.add_argument("files", nargs="*", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.generate:
        sys.exit(
            generate_merged(
                args.generate, manifest_path=args.manifest, schema_path=args.schema
            )
        )
    if args.list_licenses:
        sys.exit(list_licenses(manifest_path=args.manifest))
    if args.list_install:
        sys.exit(
            list_install(
                manifest_path=args.manifest, prefix=args.prefix, arch=args.arch
            )
        )
    if args.list_arches:
        sys.exit(
            list_arches(manifest_path=args.manifest, prefix=args.prefix, arch=args.arch)
        )
    sys.exit(main(manifest_path=args.manifest, schema_path=args.schema))
