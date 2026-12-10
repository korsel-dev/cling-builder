#!/usr/bin/env python3
"""Switch Cling's driver-side dependencies to the existing LLVM/Clang dylibs.

Run from the builder repository root after apply_llvm23_cling_patches.py has
patched Cling's CMakeLists.txt (including the DISABLE_PCH_REUSE guard).

This deliberately does NOT enable BUILD_SHARED_LIBS: LLVM 23.1.6 rejects that
combination when LLVM_LINK_LLVM_DYLIB=ON. Instead, Cling's own CMake dependency
lists are redirected to clang-cpp, and Cling libraries are allowed to link to
libLLVM.so.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLING = ROOT / "cling"


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    content = path.read_text(encoding="utf-8")
    if new in content:
        print(f"{label}: already applied")
        return
    count = content.count(old)
    if count != 1:
        raise SystemExit(
            f"{label}: expected exactly one patch anchor in {path}; found {count}"
        )
    path.write_text(content.replace(old, new, 1), encoding="utf-8")
    print(f"{label}: applied")


if not CLING.is_dir():
    raise SystemExit(f"Cling source tree not found: {CLING}")

# Allow the Cling targets to use the same shared LLVM library as Clang and the
# final executable. The compatibility script must run first because it adds
# DISABLE_PCH_REUSE to this llvm_add_library invocation.
replace_once(
    CLING / "CMakeLists.txt",
    "  # Set DISABLE_LLVM_LINK_LLVM_DYLIB to disable linking against shared LLVM\n"
    "  llvm_add_library(${name} ${ARG_ENABLE_SHARED} DISABLE_LLVM_LINK_LLVM_DYLIB DISABLE_PCH_REUSE ${ARG_UNPARSED_ARGUMENTS} ${srcs})",
    "  # Use the configured LLVM dylib for Cling targets when LLVM_LINK_LLVM_DYLIB is enabled.\n"
    "  llvm_add_library(${name} ${ARG_ENABLE_SHARED} DISABLE_PCH_REUSE ${ARG_UNPARSED_ARGUMENTS} ${srcs})",
    "Cling shared-LLVM linkage",
)

# Replace per-component Clang archives with the monolithic clang-cpp shared
# library. Keep the original component list as a fallback for builds where
# CLANG_LINK_CLANG_DYLIB is disabled.
replace_once(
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
)

replace_once(
    CLING / "lib/MetaProcessor/CMakeLists.txt",
    """set(LIBS
  clangLex
  clangAST
  clangBasic

  clingInterpreter
  clingUtils
)""",
    """if(CLANG_LINK_CLANG_DYLIB)
  set(LIBS
    clang-cpp
    clingInterpreter
    clingUtils
  )
else()
  set(LIBS
    clangLex
    clangAST
    clangBasic

    clingInterpreter
    clingUtils
  )
endif()""",
    "Cling MetaProcessor Clang linkage",
)

replace_once(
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
)

# Keep the optional libcling aggregate target consistent if it is built in a
# future workflow configuration. The normal 'cling' target does not depend on
# this aggregate target when the current minimal driver path is used.
replace_once(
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
)

# The static-driver path in this Cling revision otherwise names individual
# Clang archives. Link it against clang-cpp instead when the shared dylib is on.
replace_once(
    CLING / "tools/driver/CMakeLists.txt",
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
)

print("Cling shared-linking patches completed.")
