#!/bin/sh
# SPDX-License-Identifier: GPL-2.0
#
# Copy firmware files based on WHENCE.json manifest
#

verbose=:
# shellcheck disable=SC2209
compress=cat
compext=
destdir=
num_jobs=1
prefix=
arch=all
parallel_args_file=
install_list=

usage() {
    echo "Usage: $0 [-v] [-jN] [-p <path>] [-a <arch>] [--xz|--zstd] <destination directory>"
}

err() {
    printf "ERROR: %s\n" "$*"
    usage
    exit 1
}

warn() {
    printf "WARNING: %s\n" "$*"
}

has_gnu_parallel() {
    if command -v parallel > /dev/null; then
        # The moreutils package comes with a simpler version of "parallel"
        # that does not support the --version or -a options.  Check for
        # that first.  In some distros, installing the "parallel" package
        # will replace the moreutils version with the GNU version.
        if ! parallel --version > /dev/null 2>&1; then
            return 1
        fi
        if parallel --version | grep -Fqi 'gnu parallel'; then
           return 0
        fi
    fi
    return 1
}

while test $# -gt 0; do
    case $1 in
        -v | --verbose)
            # shellcheck disable=SC2209
            verbose=echo
            shift
            ;;

        -j*)
            num_jobs=$(echo "$1" | sed 's/-j//')
            num_jobs=${num_jobs:-1}
            if [ "$num_jobs" -gt 1 ] && ! has_gnu_parallel; then
                    warn "the GNU parallel command is required to use -j"
                    warn "running without parallel compression"
                    num_jobs=1
            fi
            shift
            ;;

        -p | --path)
            # No path in WHENCE.json begins with a dash, so an option here means
            # that the path was left out.
            case "$2" in
                "" | -*) err "$1 requires a path argument" ;;
            esac
            prefix="$2"
            shift 2
            ;;

        -a | --arch)
            case "$2" in
                all | alpha | arc | arm | aarch64 | csky | hexagon | i386 | \
                loongarch32 | loongarch64 | m68k | microblaze | mips | \
                mipsel | mips64 | mips64el | nios2 | openrisc | parisc | \
                parisc64 | ppc | ppc64 | ppc64le | powernv | riscv32 | \
                riscv64 | s390 | s390x | sh | sparc | sparc64 | um | \
                x86_64 | xtensa)
                    arch="$2"
                    shift 2
                    ;;
                *)
                    err "$1 requires 'all' or a supported Linux kernel architecture"
                    ;;
            esac
            ;;

        --xz)
            if test "$compext" = ".zst"; then
                err "cannot mix XZ and ZSTD compression"
            fi
            compress="xz --compress --quiet --stdout --check=crc32"
            compext=".xz"
            shift
            ;;

        --zstd)
            if test "$compext" = ".xz"; then
                err "cannot mix XZ and ZSTD compression"
            fi
            # shellcheck disable=SC2209
            compress="zstd --compress --quiet --stdout"
            compext=".zst"
            shift
            ;;

        -h|--help)
            usage
            exit 1
            ;;

        -*)
            # Ignore anything else that begins with - because that confuses
            # the "test" command below
            warn "ignoring option $1"
            shift
            ;;

        *)
            if test -n "$destdir"; then
                err "unknown command-line options: $*"
            fi

            destdir="$1"
            shift
            ;;
    esac
done

if test -z "$destdir"; then
    err "destination directory was not specified"
fi

# If -p <path> is specified, then only install paths/files/links that
# start with <path>.  This allows for a partial installation, e.g.
# everything only from one vendor.
prefix="${prefix#/}"

if test -d "$destdir"; then
    find "$destdir" -type d -empty >/dev/null || warn "destination folder is not empty."
fi

if test -e .git/config; then
    $verbose "Checking that WHENCE.json file is formatted properly"
    ./check_whence.py || err "check_whence.py has detected errors."
fi

trap 'rm -f "$install_list" "$parallel_args_file"' EXIT INT QUIT TERM
install_list=$(mktemp)
if [ "$num_jobs" -gt 1 ]; then
    parallel_args_file=$(mktemp)
fi

if test -n "$prefix"; then
    $verbose "installing only files and links starting with $prefix"
fi
if test "$arch" != "all"; then
    $verbose "installing only firmware for architecture $arch (plus arch 'all')"
fi

./check_whence.py --list-install --prefix "$prefix" --arch "$arch" > "$install_list" ||
    err "failed to resolve install list from WHENCE.json"

tab=$(printf '\t')

while IFS="$tab" read -r k f _; do
    if test "$k" = "Link"; then
        continue
    fi
    install -d "$destdir/$(dirname "$f")"
    $verbose "copying/compressing file $f$compext"
    if test "$compress" != "cat" && test "$k" = "RawFile"; then
        $verbose "compression will be skipped for file $f"
        if [ "$num_jobs" -gt 1 ]; then
            echo "cat \"$f\" > \"$destdir/$f\"" >> "$parallel_args_file"
        else
            cat "$f" > "$destdir/$f"
        fi
    else
        if [ "$num_jobs" -gt 1 ]; then
            echo "$compress \"$f\" > \"$destdir/$f$compext\"" >> "$parallel_args_file"
        else
            $compress "$f" > "$destdir/$f$compext"
        fi
    fi
done < "$install_list"
if [ "$num_jobs" -gt 1 ] && [ -s "$parallel_args_file" ]; then
    parallel -j"$num_jobs" -a "$parallel_args_file"
    : > "$parallel_args_file" # prepare for next run
fi

while IFS="$tab" read -r k l t; do
    if test "$k" != "Link"; then
        continue
    fi
    directory="$destdir/$(dirname "$l")"
    install -d "$directory"
    target="$(cd "$directory" && realpath -m -s "$t")"
    if test -e "$target"; then
        $verbose "creating link $l -> $t"
        if [ "$num_jobs" -gt 1 ]; then
            echo "ln -s \"$t\" \"$destdir/$l\"" >> "$parallel_args_file"
        else
            ln -s "$t" "$destdir/$l"
        fi
    else
        # Test for situations where a partial installation results in
        # a symlink to a file outside the given <path>.  This could happen,
        # for example, if <path> specifies a small subset of all the files
        # from one vendor.
        if test -n "$prefix" && ! test -e "$target$compext"; then
            warn "skipping link $l, target $t was not installed"
            continue
        fi
        $verbose "creating link $l$compext -> $t$compext"
        if [ "$num_jobs" -gt 1 ]; then
            echo "ln -s \"$t$compext\" \"$destdir/$l$compext\"" >> "$parallel_args_file"
        else
            ln -s "$t$compext" "$destdir/$l$compext"
        fi
    fi
done < "$install_list"
if [ "$num_jobs" -gt 1 ] && [ -s "$parallel_args_file" ]; then
    parallel -j"$num_jobs" -a "$parallel_args_file"
fi

# Verify no broken symlinks
if test -d "$destdir" && test "$(find "$destdir" -xtype l | wc -l)" -ne 0 ; then
    err "Broken symlinks found:\n$(find "$destdir" -xtype l)"
fi

exit 0

# vim: et sw=4 sts=4 ts=4
