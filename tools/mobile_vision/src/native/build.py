"""Generate an Android-only subset of SSL-Vision-Processor 5157610, Apache-2.0."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]

# Build in a fresh Linux directory so symlinks work even on a Windows checkout.
scratch = tempfile.TemporaryDirectory(prefix="mobile-vision-")
build = Path(scratch.name)
upstream = build / "processor"
rev = "5157610ed2a8512f78f7759aa3b5dfe3227c86f8"
url = "https://github.com/RoboCup-SSL/ssl-vision-processor.git"
subprocess.run(["git", "init", "-q", upstream], check=True)
subprocess.run(["git", "fetch", "-q", "--depth=1", url, rev], cwd=upstream, check=True)
subprocess.run(["git", "checkout", "-q", "--detach", rev], cwd=upstream, check=True)
src = upstream / "src"
os.chdir(build)


def section(text, begin, end=None):
    a = text.index(begin)
    return text[a : text.index(end, a) if end else None]


def write(name, s):
    Path(name).write_text(s)


for name in ["pattern.h", "blobs/kmeans.h", "blobs/kmeans.cpp", "blobs/match.h"]:
    shutil.copy(src / name, ".")
for path in ["eigen3", "CL"]:
    if not Path(path).exists():
        Path(path).symlink_to("/usr/include/" + path)
hpp = (src / "blobs/hypothesis.h").read_text()
cpp = (src / "blobs/hypothesis.cpp").read_text()
colors = (src / "blobs/colorupdate.cpp").read_text()
s = (
    hpp[: hpp.index("#pragma once")]
    + "// Android adaptation: only robot hypotheses, local tracking and color calibration.\n"
)
s += '#include "match.h"\n#include "pattern.h"\n#include "kmeans.cpp"\n'
s += """struct Resources {
 Eigen::Vector3i pinkReference{252,130,237},greenReference{177,250,125},yellowReference{255,245,150},blueReference{0,128,255};
 Eigen::Vector3i pink=pinkReference,green=greenReference,yellow=yellowReference,blue=blueReference;
 float referenceForce=.1f,historyForce=.7f,clippingTolerance=10;
};
struct TrackingState{int id;float confidence;};
"""
s += (
    section(hpp, "class BotHypothesis {")
    .replace(
        "void addToDetectionFrame(const Resources& r, SSL_DetectionFrame* detection);",
        "",
    )
    .replace(
        "[[nodiscard]] bool isClipping(const Resources& r, const BallHypothesis& ball) const;",
        "",
    )
)
s += section(cpp, "//atan2 implementation", "BallHypothesis::BallHypothesis")
s += section(
    cpp,
    "BotHypothesis::BotHypothesis",
    "bool BotHypothesis::isClipping(const Resources& r, const BallHypothesis",
)
s += section(cpp, "void BotHypothesis::calcPos()")
s += (
    section(
        colors,
        "static inline void updateColor",
        "\tstd::vector<Eigen::Vector3i> ballBlobs;",
    )
    .replace(", const std::list<std::unique_ptr<BallHypothesis>>& ballCandidates", "")
    .replace("Eigen::Vector3i oldField = r.field;", "")
    .replace("Eigen::Vector3i oldOrange = r.orange;", "")
    + "}\n"
)
s = s.replace(
    "class BotHypothesis {",
    "class BotHypothesis { public: virtual ~BotHypothesis()=default;",
)
write("official.inc", s)
write(
    "match.h",
    Path("match.h")
    .read_text()
    .replace("auto operator<=>(const Match&) const = default;", ""),
)
code = ""
for k in [
    "raw2quad",
    "resampling",
    "gradientDot",
    "satHorizontal",
    "satVertical",
    "satBlobCenter",
    "blobList",
]:
    text = (upstream / "kernel" / (k + ".cl")).read_text()
    code += (
        "{"
        + json.dumps(text)
        + ',"'
        + ("-DBGR" if k in ("raw2quad", "resampling") else "")
        + '"},\n'
    )
write("sources.h", code)
ndk = Path(os.environ.get("ANDROID_NDK_HOME", Path.home() / "android-ndk-r27d"))
cc = ndk / "toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android28-clang++"
names = "clGetPlatformIDs clGetDeviceIDs clCreateContext clCreateProgramWithSource clBuildProgram clCreateKernelsInProgram clReleaseProgram clReleaseContext clCreateCommandQueueWithProperties clCreateBuffer clCreateImage clSetKernelArg clEnqueueNDRangeKernel clEnqueueWriteBuffer clEnqueueReadBuffer clReleaseCommandQueue clReleaseKernel clReleaseMemObject clFinish"
# Link-time import definitions only. Android loads the vendor runtime.
write("imports.cpp", "".join('extern "C" void ' + k + "(){}\n" for k in names.split()))
subprocess.run(
    [cc, "-shared", "-Wl,-soname,libOpenCL.so", "imports.cpp", "-o", "libOpenCL.so"],
    check=True,
)
out = root / "build/android/lib/arm64-v8a"
out.mkdir(exist_ok=True, parents=True)
subprocess.run(
    [
        cc,
        "-std=c++20",
        "-fPIC",
        "-O3",
        "-DCL_TARGET_OPENCL_VERSION=200",
        "-DNDEBUG",
        "-fvisibility=hidden",
        "-shared",
        "-static-libstdc++",
        "-Wl,-z,defs",
        "-Wl,-s",
        "-I.",
        root / "src/native/processor.cpp",
        "-L.",
        "-lOpenCL",
        "-llog",
        "-o",
        out / "libhomevp.so",
    ],
    check=True,
)
