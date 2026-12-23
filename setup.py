import glob
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

from Cython.Build import cythonize
from setuptools import Extension, setup
from setuptools.command.build_ext import build_ext as _build_ext


# Does gcc compile with this header and library?
def compile_test(header, library):
    dummy_path = os.path.join(os.path.dirname(__file__), "dummy")
    command = (
        'bash -c "g++ -include '
        + header
        + " -l"
        + library
        + " -x c++ - <<<'#include <"
        + header
        + ">\nint main() {}' -o "
        + dummy_path
        + " >/dev/null 2>/dev/null && rm "
        + dummy_path
        + ' 2>/dev/null"'
    )
    return os.system(command) == 0


# Use an environment variable
max_order = os.getenv("MAX_ORDER", "6")

# Try to get from --config-settings, if present
is_max_order = [s for s in sys.argv if "--max_order" in s]
for element in is_max_order:
    max_order = re.split("[= ]", element)[1]
    sys.argv.remove(element)

print(f"Will build with KenLM max_order set to {max_order}")

FILES = (
    glob.glob("util/*.cc")
    + glob.glob("lm/*.cc")
    + glob.glob("util/double-conversion/*.cc")
    + glob.glob("python/*.cc")
)
FILES = [fn for fn in FILES if not (fn.endswith("main.cc") or fn.endswith("test.cc"))]

# We don't need -std=c++11 but python seems to be compiled with it now.  https://github.com/kpu/kenlm/issues/86
ARGS = ["-O3", "-DNDEBUG", f"-DKENLM_MAX_ORDER={max_order}", "-std=c++11"]
INCLUDE_PATHS = []

if platform.system() == "Linux":
    LIBS = ["stdc++", "rt"]
    ARGS.append("-DHAVE_CLOCKGETTIME")
elif platform.system() == "Darwin":
    LIBS = ["c++"]
else:
    LIBS = []

# Attempted fix to https://github.com/kpu/kenlm/issues/186 and https://github.com/kpu/kenlm/issues/197
if platform.system() == "Darwin":
    ARGS += ["-stdlib=libc++", "-mmacosx-version-min=10.7"]
    INCLUDE_PATHS.append("/usr/local/include")

if compile_test("zlib.h", "z"):
    ARGS.append("-DHAVE_ZLIB")
    LIBS.append("z")

if compile_test("bzlib.h", "bz2"):
    ARGS.append("-DHAVE_BZLIB")
    LIBS.append("bz2")

if compile_test("lzma.h", "lzma"):
    ARGS.append("-DHAVE_XZLIB")
    LIBS.append("lzma")


class build_ext(_build_ext):
    def run(self):
        try:
            subprocess.check_output(["cmake", "--version"])
        except OSError:
            raise RuntimeError(
                "CMake must be installed to build the following extensions: "
                + ", ".join(e.name for e in self.extensions)
            )

        ext_dir = str(Path(self.get_ext_fullpath("libkenlm")).absolute().parent)
        source_dir = str(Path(__file__).absolute().parent)

        cmake_args = [
            "-DCMAKE_LIBRARY_OUTPUT_DIRECTORY=" + ext_dir,
            "-DBUILD_SHARED_LIBS=ON",
            "-DBUILD_PYTHON_STANDALONE=ON",
            f"-DKENLM_MAX_ORDER={max_order}",
        ]
        cfg = "Debug" if self.debug else "Release"
        build_args = ["--config", cfg]

        if platform.system() == "Windows":
            cmake_args.extend(
                [
                    "-DCMAKE_WINDOWS_EXPORT_ALL_SYMBOLS=ON",
                    "-DCMAKE_RUNTIME_OUTPUT_DIRECTORY_{}={}".format(
                        cfg.upper(), ext_dir
                    ),
                    "-DCMAKE_LIBRARY_OUTPUT_DIRECTORY_{}={}".format(
                        cfg.upper(), ext_dir
                    ),
                    "-DCMAKE_ARCHIVE_OUTPUT_DIRECTORY_{}={}".format(
                        cfg.upper(), ext_dir
                    ),
                ]
            )
            if sys.maxsize > 2**32:
                cmake_args.extend(["-A", "x64"])
            build_args.extend(["--", "/m"])
        else:
            cmake_args.extend(["-DCMAKE_BUILD_TYPE=" + cfg])
            build_args.extend(["--", "-j4"])

        env = {
            **os.environ,
            "CXXFLAGS": f'{os.environ.get("CXXFLAGS", "")} -fPIC -DVERSION_INFO=\\"{self.distribution.get_version()}\\"',
        }

        if not os.path.exists(self.build_temp):
            os.makedirs(self.build_temp)
        subprocess.check_call(
            ["cmake", "-S", source_dir, *cmake_args], cwd=self.build_temp, env=env
        )
        subprocess.check_call(
            ["cmake", "--build", ".", *build_args], cwd=self.build_temp
        )

        return _build_ext.run(self)


ext_modules = cythonize(
    [
        Extension(
            depends=["python/BuildStandalone.cmake"],
            extra_compile_args=ARGS,
            include_dirs=[".", *INCLUDE_PATHS],
            language="c++",
            libraries=LIBS,
            define_macros=[
                ("Py_LIMITED_API", 0x030C0000),
            ],
            name="kenlm",
            py_limited_api=True,
            sources=[*FILES, "python/kenlm.pyx"],
        ),
    ]
)

setup(
    cmdclass={"build_ext": build_ext},
    ext_modules=ext_modules,
    include_package_data=True,
    name="kenlm",
    options={"bdist_wheel": {"py_limited_api": "cp312"}},
    version="0.2.0",
)
