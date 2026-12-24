#pragma once
#include <algorithm>
#include <array>
#include <bit>
#include <charconv>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <thread>
#include <unordered_map>
#include <vector>
#include <zlib.h>
using namespace std;
namespace fs = std::filesystem;
using U = uint32_t;
using N = uint64_t;
void check(bool ok) {
  if (!ok)
    throw runtime_error("invalid price pool input or output");
}
struct Reader {
  const char *p, *end;
  Reader(const string &s) : p(s.data()), end(p + s.size()) {}
  bool pop(char c) {
    if (p == end || *p != c)
      return false;
    ++p;
    return true;
  }
  void take(char c) { check(pop(c)); }
  U num() {
    U n;
    auto r = from_chars(p, end, n);
    check(r.ec == errc{});
    p = r.ptr;
    return n;
  }
  string token(char c) {
    auto begin = p;
    while (p != end && *p != c)
      ++p;
    string s(begin, p);
    take(c);
    return s;
  }
};
string inflateFile(fs::path file) {
  gzFile f = gzopen(file.c_str(), "rb");
  check(f);
  char buf[65536];
  string out;
  for (int n; (n = gzread(f, buf, sizeof buf)) > 0;)
    out.append(buf, n);
  check(gzeof(f) && gzclose(f) == Z_OK);
  return out;
}
