// The two macros of GT3 Revisited's test framework, for its touch tests and ours.
#pragma once
#include <cstdio>
#include <functional>
#include <vector>
inline std::vector<std::function<void()>> &tests() { static std::vector<std::function<void()>> all; return all; }
inline int &failures() { static int n = 0; return n; }
struct Test { Test(std::function<void()> run) { tests().push_back(std::move(run)); } };
#define TEST(name) static void name(); static Test name##_test{name}; static void name()
#define CHECK(cond) do { if (!(cond)) { std::printf("%s:%d: %s\n", __FILE__, __LINE__, #cond); ++failures(); } } while (0)
