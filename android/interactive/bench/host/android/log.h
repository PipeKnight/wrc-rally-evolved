#pragma once
#include <cstdio>
#define ANDROID_LOG_INFO 4
#define __android_log_print(level, tag, ...) (std::fprintf(stderr, "[" tag "] " __VA_ARGS__), std::fputc('\n', stderr))
