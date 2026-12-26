// OrionのUVCカメラでMJPEGの撮影サイズを切り替え、圧縮フレームを取得する。
#include <errno.h>
#include <fcntl.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

enum { COUNT = 3 };
struct camera {
    int fd, streaming;
    void *maps[COUNT];
    size_t lengths[COUNT];
};

static int call(int fd, unsigned long op, void *arg) {
    int ret;
    do { ret = ioctl(fd, op, arg); } while (ret < 0 && errno == EINTR);
    return ret;
}

struct camera *uvc_open(const char *path) {
    struct camera *c = calloc(1, sizeof(*c));
    if (!c) return NULL;
    c->fd = open(path, O_RDWR | O_NONBLOCK | O_CLOEXEC);
    if (c->fd < 0) { free(c); return NULL; }
    return c;
}

static int stop(struct camera *c) {
    int type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    int result = 0;
    if (c->streaming) result = call(c->fd, VIDIOC_STREAMOFF, &type);
    c->streaming = 0;
    for (int i = 0; i < COUNT; ++i) {
        if (c->maps[i]) munmap(c->maps[i], c->lengths[i]);
        c->maps[i] = NULL;
    }
    return result;
}

void uvc_close(struct camera *c) {
    stop(c);
    close(c->fd);
    free(c);
}

int uvc_start(struct camera *c, unsigned w, unsigned h, unsigned fps) {
    int type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    struct v4l2_requestbuffers req = {.type=type, .memory=V4L2_MEMORY_MMAP};
    if (c->streaming && (stop(c) < 0 || call(c->fd, VIDIOC_REQBUFS, &req) < 0)) return -1;
    struct v4l2_format fmt = {.type=type};
    fmt.fmt.pix.width = w;
    fmt.fmt.pix.height = h;
    fmt.fmt.pix.pixelformat = V4L2_PIX_FMT_MJPEG;
    if (call(c->fd, VIDIOC_S_FMT, &fmt) < 0 || fmt.fmt.pix.width != w ||
        fmt.fmt.pix.height != h || fmt.fmt.pix.pixelformat != V4L2_PIX_FMT_MJPEG) return -1;
    struct v4l2_streamparm parm = {.type=type};
    if (call(c->fd, VIDIOC_G_PARM, &parm) < 0) return -1;
    struct v4l2_fract *f = &parm.parm.capture.timeperframe;
    // S_FMTで目的の周期になった場合はUSB再交渉を省く。
    if (!f->numerator || abs((int)(f->denominator/f->numerator)-(int)fps) > 1) {
        f->numerator = 1;
        f->denominator = fps;
        if (call(c->fd, VIDIOC_S_PARM, &parm) < 0 || !f->numerator ||
            abs((int)(f->denominator/f->numerator)-(int)fps) > 1) return -1;
    }
    req.count = COUNT;
    if (call(c->fd, VIDIOC_REQBUFS, &req) < 0 || req.count < COUNT) return -1;
    for (unsigned i = 0; i < COUNT; ++i) {
        struct v4l2_buffer buf = {.type=type, .memory=V4L2_MEMORY_MMAP, .index=i};
        if (call(c->fd, VIDIOC_QUERYBUF, &buf) < 0) return -1;
        void *p = mmap(NULL, buf.length, PROT_READ | PROT_WRITE, MAP_SHARED, c->fd, buf.m.offset);
        if (p == MAP_FAILED) return -1;
        c->maps[i] = p;
        c->lengths[i] = buf.length;
        if (call(c->fd, VIDIOC_QBUF, &buf) < 0) return -1;
    }
    if (call(c->fd, VIDIOC_STREAMON, &type) < 0) return -1;
    c->streaming = 1;
    return 0;
}

int uvc_controls(struct camera *c, int frequency, int exposure, int gain) {
    struct v4l2_control settings[] = {
        {.id=V4L2_CID_POWER_LINE_FREQUENCY, .value=frequency},
        {.id=V4L2_CID_EXPOSURE_AUTO, .value=V4L2_EXPOSURE_MANUAL},
        {.id=V4L2_CID_EXPOSURE_ABSOLUTE, .value=exposure},
        {.id=V4L2_CID_GAIN, .value=gain}
    };
    for (unsigned i = 0; i < sizeof(settings)/sizeof(settings[0]); ++i)
        if (call(c->fd, VIDIOC_S_CTRL, &settings[i]) < 0) return -1;
    return 0;
}

int uvc_read(struct camera *c, void *out, unsigned capacity) {
    struct pollfd pfd = {.fd=c->fd, .events=POLLIN};
    struct v4l2_buffer buf = {.type=V4L2_BUF_TYPE_VIDEO_CAPTURE, .memory=V4L2_MEMORY_MMAP};
    if (poll(&pfd, 1, 1000) <= 0 || call(c->fd, VIDIOC_DQBUF, &buf) < 0) return -1;
    if (buf.index >= COUNT || buf.bytesused > c->lengths[buf.index] || buf.bytesused > capacity) return -1;
    int n = buf.flags & V4L2_BUF_FLAG_ERROR ? 0 : (int)buf.bytesused;
    if (out && n) memcpy(out, c->maps[buf.index], n);
    if (call(c->fd, VIDIOC_QBUF, &buf) < 0) return -1;
    return n;
}
