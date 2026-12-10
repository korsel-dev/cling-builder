#!/usr/bin/env python3
"""Switch Cling's driver-side dependencies to the existing LLVM/Clang dylibs.

Run from the builder repository root after apply_llvm23_cling_patches.py.

The script deliberately does not enable BUILD_SHARED_LIBS: LLVM 23.1.6 rejects
that combination when LLVM_LINK_LLVM_DYLIB=ON. Instead, it redirects Cling's
Clang dependencies to clang-cpp when CLANG_LINK_CLANG_DYLIB is enabled and
allows Cling libraries to link against the configured LLVM dylib.

All patch anchors are validated before any file is written. This avoids a
partially patched source tree when an upstream CMakeLists.txt changes.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLING = ROOT / "cling"


def apply_patches() -> None:
    if not CLING.is_dir():
        raise SystemExit(f"Cling source tree not found: {CLING}")

    # Each tuple is: (file, old text, replacement text, diagnostic label).
    patches: list[tuple[Path, str, str, str]] = [
        (
            CLING / "CMakeLists.txt",
            "  # Set DISABLE_LLVM_LINK_LLVM_DYLIB to disable linking against shared LLVM\n"
            "  llvm_add_library(${name} ${ARG_ENABLE_SHARED} DISABLE_LLVM_LINK_LLVM_DYLIB DISABLE_PCH_REUSE ${ARG_UNPARSED_ARGUMENTS} ${srcs})",
            "  # Use the configured LLVM dylib for Cling targets when LLVM_LINK_LLVM_DYLIB is enabled.\n"
            "  llvm_add_library(${name} ${ARG_ENABLE_SHARED} DISABLE_PCH_REUSE ${ARG_UNPARSED_ARGUMENTS} ${srcs})",
            "Cling shared-LLVM linkage",
        ),
        (
            CLING / "lib/Interpreter/CMakeLists.txt",
            """set(LIBS
  clingUtils
  clangCodeGen
  clangDriver
  clangOptions
  clangFrontend
  clangInterpreter
  clangParse
  clangSema
  clangAnalysis
  clangEdit
  clangRewrite
  clangRewriteFrontend
  clangSerialization
  clangAST
  clangBasic
  clangLex
)""",
            """if(CLANG_LINK_CLANG_DYLIB)
  set(LIBS
    clingUtils
    clang-cpp
  )
else()
  set(LIBS
    clingUtils
    clangCodeGen
    clangDriver
    clangOptions
    clangFrontend
    clangInterpreter
    clangParse
    clangSema
    clangAnalysis
    clangEdit
    clangRewrite
    clangRewriteFrontend
    clangSerialization
    clangAST
    clangBasic
    clangLex
  )
endif()""",
            "Cling Interpreter Clang linkage",
        ),
        (
            CLING / "lib/MetaProcessor/CMakeLists.txt",
            """add_cling_library(clingMetaProcessor OBJECT
  Display.cpp
  InputValidator.cpp
  MetaLexer.cpp
  MetaParser.cpp
  MetaProcessor.cpp
  MetaSema.cpp

  LINK_LIBS
  clangLex
  clangAST
  clangBasic

  clingInterpreter
  clingUtils
)""",
            """if(CLANG_LINK_CLANG_DYLIB)
  set(CLING_METAPROCESSOR_CLANG_LIBS clang-cpp)
else()
  set(CLING_METAPROCESSOR_CLANG_LIBS
    clangLex
    clangAST
    clangBasic
  )
endif()

add_cling_library(clingMetaProcessor OBJECT
  Display.cpp
  InputValidator.cpp
  MetaLexer.cpp
  MetaParser.cpp
  MetaProcessor.cpp
  MetaSema.cpp

  LINK_LIBS
  ${CLING_METAPROCESSOR_CLANG_LIBS}
  clingInterpreter
  clingUtils
)""",
            "Cling MetaProcessor Clang linkage",
        ),
        (
            CLING / "lib/Utils/CMakeLists.txt",
            """set(LIBS
  clangCodeGen
  clangDriver
  clangFrontend
  clangParse
  clangSema
  clangAnalysis
  clangEdit
  clangRewrite
  clangRewriteFrontend
  clangSerialization
  clangAST
  clangBasic
  clangLex
)""",
            """if(CLANG_LINK_CLANG_DYLIB)
  set(LIBS clang-cpp)
else()
  set(LIBS
    clangCodeGen
    clangDriver
    clangFrontend
    clangParse
    clangSema
    clangAnalysis
    clangEdit
    clangRewrite
    clangRewriteFrontend
    clangSerialization
    clangAST
    clangBasic
    clangLex
  )
endif()""",
            "Cling Utils Clang linkage",
        ),
        (
            CLING / "tools/libcling/CMakeLists.txt",
            """set(LIBS
  clangAnalysis
  clangDriver
  clangFrontend
  clangParse
  clangSema
  clangAST
  clangLex
  clangSerialization
  clangCodeGen
  clangBasic
  clangEdit
  clangInterpreter

  clingUtils
)""",
            """if(CLANG_LINK_CLANG_DYLIB)
  set(LIBS
    clang-cpp
    clingUtils
  )
else()
  set(LIBS
    clangAnalysis
    clangDriver
    clangFrontend
    clangParse
    clangSema
    clangAST
    clangLex
    clangSerialization
    clangCodeGen
    clangBasic
    clangEdit
    clangInterpreter

    clingUtils
  )
endif()""",
            "Cling libcling aggregate Clang linkage",
        ),
        (
            CLING / "tools/driver/CMakeLists.txt",
            # The blank line between clangFrontendTool and clingUserInterface is
            # present in the pinned Cling revision and is significant here.
            """  set(LIBS
    clangASTMatchers
    clangFrontendTool

    clingUserInterface
  )""",
            """  if(CLANG_LINK_CLANG_DYLIB)
    set(LIBS
      clang-cpp
      clingUserInterface
    )
  else()
    set(LIBS
      clangASTMatchers
      clangFrontendTool
      clingUserInterface
    )
  endif()""",
            "Cling driver Clang linkage",
        ),
    ]

    # Validate every anchor first, staging the resulting contents in memory.
    staged: dict[Path, str] = {}
    outcomes: list[tuple[str, str]] = []
    failures: list[str] = []

    for path, old, new, label in patches:
        if path not in staged:
            if not path.is_file():
                failures.append(f"{label}: required file not found: {path}")
                continue
            staged[path] = path.read_text(encoding="utf-8")

        content = staged[path]
        if new in content:
            outcomes.append((label, "already applied"))
            continue

        count = content.count(old)
        if count != 1:
            failures.append(
                f"{label}: expected exactly one patch anchor in {path}; found {count}"
            )
            continue

        staged[path] = content.replace(old, new, 1)
        outcomes.append((label, "will apply"))

    if failures:
        raise SystemExit("\n".join(failures))

    # No source files are written until all patch anchors have passed validation.
    for path, content in staged.items():
        original = path.read_text(encoding="utf-8")
        if content != original:
            path.write_text(content, encoding="utf-8", newline="")

    for label, status in outcomes:
        print(f"{label}: {status}")

    # Check whitespace errors in both source repositories after patching.
    for source_tree in (ROOT / "llvm-project", CLING):
        if (source_tree / ".git").is_dir():
            subprocess.run(
                ["git", "-C", str(source_tree), "diff", "--check"],
                check=True,
            )

    print("Cling shared-linking patches completed successfully.")


if __name__ == "__main__":
    apply_patches()
