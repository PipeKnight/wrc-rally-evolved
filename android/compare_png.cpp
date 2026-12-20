// Compare two local Android checkpoints without producing modified images.
// Build with c++ -O2 compare_png.cpp -lpng -o compare_png
#include <png.h>
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <stdexcept>
#include <vector>

struct RGB {
    png_uint_32 w, h;
    std::vector<unsigned char> data;
    explicit RGB(const char* path) {
        png_image p{};
        p.version = PNG_IMAGE_VERSION;
        if (!png_image_begin_read_from_file(&p, path))
            throw std::runtime_error(p.message);
        struct Cleanup {
            png_image& img;
            ~Cleanup() { png_image_free(&img); }
        } guard{p};
        if (p.width > 4096 || p.height > 4096 || !p.width || !p.height)
            throw std::runtime_error("invalid Android image size");
        w = p.width;
        h = p.height;
        p.format = PNG_FORMAT_RGB;
        data.resize(PNG_IMAGE_SIZE(p));
        if (!png_image_finish_read(&p, nullptr, data.data(), 0, nullptr))
            throw std::runtime_error(p.message);
    }
};
int main(int argc, char** argv) try {
    if (argc < 3) throw std::runtime_error("compare_png reference.png candidate.png ...");
    const RGB ref(argv[1]);
    for (int j = 2; j < argc; ++j) {
        const RGB b(argv[j]);
        if (ref.w != b.w || ref.h != b.h) throw std::runtime_error("size mismatch");
        uint64_t changed = 0, major = 0, error = 0;
        for (size_t i = 0; i < ref.data.size(); i += 3) {
            int largest = 0;
            for (size_t c = i; c < i+3; ++c) {
                int delta = std::abs(int(ref.data[c])-int(b.data[c]));
                largest = std::max(largest,delta);
                error += delta;
            }
            changed += largest != 0;
            major += largest > 16;
        }
        std::printf("%s differing=%.4f%% over16=%.4f%% mean_abs_rgb=%.5f\n",argv[j],
            changed*300.0/ref.data.size(),major*300.0/ref.data.size(),double(error)/ref.data.size());
    }
} catch(const std::exception& e) {
    std::fprintf(stderr,"%s\n",e.what());
    return 2;
}
