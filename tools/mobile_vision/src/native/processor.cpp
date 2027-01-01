// Portions adapted from SSL Vision Processor, Copyright 2024 Felix Weinmann.
// Mobile camera adapter for SSL Vision Processor. See LICENSE-processor.md.
#include <CL/cl.h>
#include <android/log.h>
#include <arm_neon.h>
#include <jni.h>

#include <algorithm>
#include <array>
#include <eigen3/Eigen/Geometry>
#include <list>
#include <memory>
#include <stdexcept>
#include <vector>

#include "official.inc"
using namespace std;
using namespace Eigen;
using Bot = unique_ptr<BotHypothesis>;
struct Raw {
  float x, y;
  unsigned char rgb[6];
  float circ, score;
} __attribute__((packed));
static_assert(sizeof(Raw) == 22);
struct Kernel {
  const char* source;
  const char* options;
};
static Kernel code[] = {
#include "sources.h"
};
#define LOG(...) __android_log_print(ANDROID_LOG_INFO, "MobileVisionVP", __VA_ARGS__)
#define OK(x)                                      \
  do {                                             \
    cl_int status = (x);                           \
    if (status) {                                  \
      LOG("OpenCL line %d: %d", __LINE__, status); \
      throw runtime_error("OpenCL");               \
    }                                              \
  } while (0)
#define ARG(i, j, x) OK(clSetKernelArg(k[i], j, sizeof(x), &(x)))
struct Track {
  bool valid = false;
  Vector3f state, velocity;
  double time;
};
struct Engine {
  cl_context ctx{};
  cl_command_queue q{};
  cl_kernel k[7]{};
  cl_mem src{}, matches{}, counter{}, im[9]{};
  size_t raw[2] = {640, 360}, flat[2] = {850, 478};
  unsigned char bgr[640 * 360 * 3];
  Raw result[2000];
  float zoom = 1, scale = 2.29338f, ox = -976.842f, oy = -546.421f;
  Resources r;
  Track tracks[16]{};
  ~Engine() {
    if (q) clFinish(q);
    for (auto obj : im)
      if (obj) clReleaseMemObject(obj);
    for (auto obj : {src, matches, counter})
      if (obj) clReleaseMemObject(obj);
    for (auto obj : k)
      if (obj) clReleaseKernel(obj);
    if (q) clReleaseCommandQueue(q);
    if (ctx) clReleaseContext(ctx);
  }
  void init(bool crop) {
    if (crop) {
      zoom = 1.445f;
      scale = 1.90f;
      ox /= zoom;
      oy /= zoom;
      flat[0] = 710;
      flat[1] = 398;
    }
    cl_platform_id platform;
    cl_device_id d;
    cl_int err;
    OK(clGetPlatformIDs(1, &platform, nullptr));
    OK(clGetDeviceIDs(platform, CL_DEVICE_TYPE_GPU, 1, &d, nullptr));
    ctx = clCreateContext(nullptr, 1, &d, nullptr, nullptr, &err);
    OK(err);
    q = clCreateCommandQueueWithProperties(ctx, d, nullptr, &err);
    OK(err);
    for (int i = 0; i < 7; i++) {
      auto prog =
          clCreateProgramWithSource(ctx, 1, &code[i].source, nullptr, &err);
      OK(err);
      err = clBuildProgram(prog, 1, &d, code[i].options, nullptr, nullptr);
      if (!err) err = clCreateKernelsInProgram(prog, 1, k + i, nullptr);
      clReleaseProgram(prog);
      OK(err);
    }
    src = clCreateBuffer(ctx, CL_MEM_READ_ONLY, sizeof(bgr), nullptr, &err);
    OK(err);
    matches =
        clCreateBuffer(ctx, CL_MEM_READ_WRITE, sizeof(result), nullptr, &err);
    OK(err);
    counter = clCreateBuffer(ctx, CL_MEM_READ_WRITE, 8, nullptr, &err);
    OK(err);
    for (int i = 0; i < 9; i++) {
      cl_image_format f = {(cl_uint)(i == 4 ? CL_RGBA : CL_R),
                           (cl_uint)(i < 5 ? CL_UNSIGNED_INT8 : CL_FLOAT)};
      cl_image_desc desc{};
      desc.image_type = CL_MEM_OBJECT_IMAGE2D;
      desc.image_width = i < 4 ? 640 : flat[0];
      desc.image_height = i < 4 ? 360 : flat[1];
      im[i] = clCreateImage(ctx, CL_MEM_READ_WRITE, &f, &desc, nullptr, &err);
      OK(err);
    }
    ARG(0, 0, src);
    for (int j = 0; j < 4; j++) {
      ARG(0, j + 1, im[j]);
      ARG(1, j, im[j]);
    }
    struct {
      int w, h;
      float f, x, y, k, r[9], c[3];
    } model = {640,
               360,
               475 * zoom,
               320,
               180,
               0,
               {1, 0, 0, 0, -1, 0, 0, 0, -1},
               {0, 0, 1540}};
    float height = 90;
    ARG(1, 4, im[4]);
    ARG(1, 5, model);
    ARG(1, 6, height);
    ARG(1, 7, scale);
    ARG(1, 8, ox);
    ARG(1, 9, oy);
    for (int i = 2; i <= 5; i++) {
      ARG(i, 0, im[i + 2]);
      ARG(i, 1, im[i + 3]);
    }
    int step = (int)ceilf(25 / scale) / 3, radius = ceilf(20 / scale),
        small = floorf(20 / scale), limit = 2000;
    float threshold = 15, minimum = 0;
    ARG(2, 2, step);
    ARG(5, 2, radius);
    ARG(6, 0, im[4]);
    ARG(6, 1, im[8]);
    ARG(6, 2, matches);
    ARG(6, 3, counter);
    ARG(6, 4, threshold);
    ARG(6, 5, minimum);
    ARG(6, 6, small);
    ARG(6, 7, limit);
    LOG("ready %zux%zu", flat[0], flat[1]);
  }
  void rgba(const unsigned char* buf) {
    for (int i = 0; i < 640 * 360; i += 16) {
      auto u = vld4q_u8(buf + i * 4);
      uint8x16x3_t out = {{u.val[2], u.val[1], u.val[0]}};
      vst3q_u8(bgr + i * 3, out);
    }
  }
  void nv21(const unsigned char* buf) {
    for (int j = 0; j < 360; j++)
      for (int i = 0; i < 640; i++) {
        int p = j * 640 + i;
        int y = 298 * (buf[j * 2560 + 2 * i] - 16) + 128,
            v = buf[921600 + 2 * p] - 128, u = buf[921600 + 2 * p + 1] - 128;
        bgr[3 * p] = clamp((y + 516 * u) >> 8, 0, 255);
        bgr[3 * p + 1] = clamp((y - 100 * u - 208 * v) >> 8, 0, 255);
        bgr[3 * p + 2] = clamp((y + 409 * v) >> 8, 0, 255);
      }
  }
  int extract() {
    int count[2] = {};
    OK(clEnqueueWriteBuffer(q, src, CL_FALSE, 0, sizeof(bgr), bgr, 0, nullptr,
                            nullptr));
    OK(clEnqueueWriteBuffer(q, counter, CL_TRUE, 0, 8, count, 0, nullptr,
                            nullptr));
    for (int i = 0; i < 7; i++) {
      size_t* range = i == 0 ? raw : i == 3 ? flat + 1 : flat;
      OK(clEnqueueNDRangeKernel(q, k[i], i == 3 || i == 4 ? 1 : 2, nullptr,
                                range, nullptr, 0, nullptr, nullptr));
    }
    OK(clEnqueueReadBuffer(q, counter, CL_TRUE, 0, 8, count, 0, nullptr,
                           nullptr));
    int n = clamp(count[0], 0, 2000);
    if (n)
      OK(clEnqueueReadBuffer(q, matches, CL_TRUE, 0, n * sizeof(Raw), result, 0,
                             nullptr, nullptr));
    return n;
  }
  // Mobile adaptation of the circularly ordered search in
  // processor/src/main.cpp. Remove multiple peaks for the same patch and bound
  // the cost of clutter.
  int process(double now, int enabled, float* out) {
    int n = extract();
    vector<Match> points;
    for (int i = 0; i < n; i++) {
      auto& z = result[i];
      auto c = z.rgb;
      if (!isfinite(z.x) || !isfinite(z.y)) continue;
      Match m{{ox + scale * z.x, oy + scale * z.y},
              {c[0], c[1], c[2]},
              {c[3], c[4], c[5]},
              z.circ,
              z.score};
      auto it = find_if(points.begin(), points.end(), [&](auto& a) {
        return (a.pos - m.pos).squaredNorm() < 144;
      });
      if (it == points.end())
        points.push_back(m);
      else if (m.circ > it->circ)
        *it = m;
    }
    list<Bot> bots;
    for (int id = 0; id < 16; id++) {
      Track& t = tracks[id];
      if (!t.valid) continue;
      float dt = now - t.time;
      if (dt <= 0 || dt > .08f || !(enabled & (1 << id))) {
        t.valid = false;
        continue;
      }
      auto pred = (t.state + t.velocity * dt).eval();
      Rotation2Df rot(pred.z());
      const Match* near[5] = {};
      for (int j = 0; j < 5; j++) {
        Vector2f center = pred.head<2>() + rot * patternPos[j];
        float best = powf(20 + 6500 * min(dt, .05f) * min(dt, .05f), 2);
        for (auto& a : points) {
          float dist = (a.pos - center).squaredNorm();
          if (dist < best) {
            best = dist;
            near[j] = &a;
          }
        }
      }
      auto b = make_unique<TrackedBotHypothesis>(r, TrackingState{id, 1}, pred,
                                                 near[0], near[1], near[2],
                                                 near[3], near[4]);
      if (b->score > .2f && b->blobAmount >= 4) bots.push_back(std::move(b));
    }
    // Prefer a confirmed track if the new layout implies an instantaneous ID
    // change. Always require fresh, colour-compatible points; never output a
    // predicted pose alone.
    for (auto& center : points) {
      vector<Match*> near;
      for (auto& p : points) {
        float d = (p.pos - center.pos).squaredNorm();
        if (d >= 40 * 40 && d <= 90 * 90) near.push_back(&p);
      }
      int size = near.size();
      if (size < 4 || size > 12) continue;
      sort(near.begin(), near.end(), [&](auto* a, auto* b) {
        auto u = a->pos - center.pos, v = b->pos - center.pos;
        return atan2_fast(u.y(), u.x()) < atan2_fast(v.y(), v.x());
      });
      Bot best;
      for (int a = 0; a < size; a++)
        for (int b = a + 1; b < a + size - 2; b++)
          for (int c = b + 1; c < a + size - 1; c++)
            for (int e = c + 1; e < a + size; e++) {
              auto A = near[a], B = near[b % size], C = near[c % size],
                   D = near[e % size];
              if ((B->pos - C->pos).squaredNorm() > 10000 ||
                  (A->pos - D->pos).squaredNorm() < 6400)
                continue;

              DetectionBotHypothesis z(r, &center, A, B, C, D);
              if (z.score > .2f && (!best || z.score > best->score))
                best = make_unique<DetectionBotHypothesis>(z);
            }
      if (best) {
        for (const auto& other : bots) {
          if (dynamic_cast<TrackedBotHypothesis*>(other.get()) &&
              best->botId != other->botId &&
              (best->pos - other->pos).squaredNorm() < 45 * 45) {
            best.reset();
            break;
          }
        }
        if (best) bots.push_back(std::move(best));
      }
    }
    bots.sort([](auto& a, auto& b) { return a->score > b->score; });
    for (auto a = bots.begin(); a != bots.end(); a++) {
      for (auto b = next(a); b != bots.end();) {
        if ((*a)->isClipping(r, **b))
          b = bots.erase(b);
        else
          ++b;
      }
    }
    updateColors(r, bots);
    int mask = 0;
    for (auto& track : tracks)
      if (track.valid && now - track.time > .08) track.valid = false;
    for (auto& b : bots) {
      b->recalcPostColorCalib(r);
      int id = b->botId;
      if (id < 0 || id >= 16 || !(enabled & (1 << id)) || (mask & (1 << id)) ||
          b->score <= .2f)
        continue;
      Track& t = tracks[id];
      Vector3f nextPos{b->pos.x(), b->pos.y(), b->orientation};
      float dt = now - t.time;
      if (t.valid && dt > .002 && dt < .08) {
        auto vel = ((nextPos - t.state) / dt).eval();
        vel.z() = remainderf(nextPos.z() - t.state.z(), 2 * M_PI) / dt;
        t.velocity = .5f * (t.velocity + vel);
      } else
        t.velocity.setZero();
      t.state = nextPos;
      t.time = now;
      t.valid = true;
      // Convert VP's 90 mm projection plane back to normalized pixels.
      // The shared serializer then applies the per-ID height exactly once.
      out[4 * id] = 640 + nextPos.x() * 950.f / 1450;
      out[4 * id + 1] = 360 - nextPos.y() * 950.f / 1450;
      out[4 * id + 2] = nextPos.z();
      out[4 * id + 3] = b->score;
      mask |= 1 << id;
    }
    return mask;
  }
};
extern "C" JNIEXPORT jlong JNICALL
Java_local_ssl_home_VP_create(JNIEnv*, jclass, jboolean crop) {
  try {
    auto e = make_unique<Engine>();
    e->init(crop);
    return reinterpret_cast<jlong>(e.release());
  } catch (...) {
    return 0;
  }
}
extern "C" JNIEXPORT void JNICALL Java_local_ssl_home_VP_free(JNIEnv*, jclass,
                                                              jlong h) {
  delete reinterpret_cast<Engine*>(h);
}
extern "C" JNIEXPORT jint JNICALL Java_local_ssl_home_VP_run(
    JNIEnv* env, jclass, jlong h, jobject pixels, jbyteArray yuv, jdouble time,
    jint enabled, jfloatArray output) {
  try {
    Engine& e = *reinterpret_cast<Engine*>(h);
    if (pixels) {
      if (env->GetDirectBufferCapacity(pixels) < 640 * 360 * 4) return -1;
      e.rgba(static_cast<unsigned char*>(env->GetDirectBufferAddress(pixels)));
    } else {
      if (!yuv || env->GetArrayLength(yuv) < 1382400) return -1;
      jbyte* data = env->GetByteArrayElements(yuv, nullptr);
      if (!data) return -1;
      e.nv21(reinterpret_cast<unsigned char*>(data));
      env->ReleaseByteArrayElements(yuv, data, JNI_ABORT);
    }
    float values[64] = {};
    int bits = e.process(time, enabled, values);
    env->SetFloatArrayRegion(output, 0, 64, values);
    return bits;
  } catch (...) {
    return -1;
  }
}
