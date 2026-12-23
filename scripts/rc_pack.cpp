// Pack workplace schedules as code-indexed gzip JSON. Input is numeric TSV from
#include <climits>
// rc_static.py.
#include <algorithm>
#include <array>
#include <charconv>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <mutex>
#include <thread>
#include <unordered_map>
#include <vector>
#include <zlib.h>
using namespace std;
namespace fs = std::filesystem;
using U = uint32_t;
using Bits = uint64_t;
const U states = 51;
const U stride = 1 << 24;
fs::path src, dest;
vector<string> names, codes;

void require(bool ok) {
  if (!ok)
    throw runtime_error("Invalid input or failed write");
}
struct Input {
  ifstream in;
  string line;
  const char *p, *end;
  Input(string file) : in(src / file) { require(in.good()); }
  bool next() {
    if (!getline(in, line)) {
      require(in.eof());
      return false;
    }
    p = line.data();
    end = p + line.size();
    return true;
  }
  template <class T = U> T number() {
    T v;
    auto r = from_chars(p, end, v);
    require(r.ec == errc{} && (r.ptr == end || *r.ptr == '\t'));
    p = r.ptr + (r.ptr < end);
    return v;
  }
};
template <class T> T &grow(vector<T> &v, U i) {
  if (v.size() <= i)
    v.resize(i + 1);
  return v[i];
}
struct Office {
  U id;
  Bits roles;
};
struct Bundle {
  U state;
  vector<U> ids;
  size_t hash = 0;
};
struct List {
  vector<Office> entries;
  unordered_map<Bits, vector<Bundle>> filtered;
};
vector<List> lists;
vector<vector<U>> schedules;
mutex locks[4096];
// A list can span multiple states and an office may occur in multiple provider
// groups.
const vector<Bundle> &eligible(U lid, Bits roles) {
  lock_guard guard(locks[lid % 4096]);
  auto &l = lists.at(lid);
  auto [it, created] = l.filtered.try_emplace(roles);
  auto &out = it->second;
  if (created) {
    for (auto o : l.entries)
      if (o.roles & roles) {
        U s = o.id / stride, pid = o.id % stride;
        if (out.empty() || out.back().state != s)
          out.push_back({s, {}});
        auto &b = out.back();
        b.ids.push_back(pid);
        b.hash = b.hash * 1000003 + pid + 1;
      }
  }
  return out;
}
void loadProviders() {
  vector<vector<Office>> groups;
  for (U s = 0; s < states; s++) {
    Input f(names[s]);
    while (f.next()) {
      U pg = f.number(), pid = f.number();
      require(pid < stride);
      grow(groups, pg).push_back({s * stride + pid, f.number<Bits>()});
    }
  }
  Input f("lists");
  while (f.next()) {
    U lid = f.number(), pg = f.number();
    auto &v = grow(lists, lid).entries;
    if (pg < groups.size())
      v.insert(v.end(), groups[pg].begin(), groups[pg].end());
  }
  groups.clear();
  for (auto &l : lists) {
    auto &v = l.entries;
    sort(v.begin(), v.end(), [](auto a, auto b) { return a.id < b.id; });
    size_t n = 0;
    for (auto o : v) {
      if (n && v[n - 1].id == o.id)
        v[n - 1].roles |= o.roles;
      else
        v[n++] = o;
    }
    v.resize(n);
  }
  Input g("sets");
  while (g.next()) {
    U sid = g.number(), lid = g.number();
    auto &v = grow(schedules, sid);
    if (lid < lists.size() && !lists[lid].entries.empty())
      v.push_back(lid);
  }
}
using Mask = array<Bits, 98>;
vector<Mask> masks;
U words = 0;
void loadMasks(bool blob) {
  Input f("members");
  while (f.next()) {
    U nid = f.number();
    auto &m = grow(masks, nid);
    if (blob) {
      U w = 0;
      while (f.p < f.end) {
        auto start = f.end - f.p > 16 ? f.end - 16 : f.p;
        auto r = from_chars(start, f.end, m.at(w++), 16);
        require(r.ec == errc{} && r.ptr == f.end);
        f.end = start;
      }
      words = max(words, w);
    } else {
      U n = f.number() - 1;
      m.at(n / 64) |= Bits(1) << (n % 64);
      words = max(words, n / 64 + 1);
    }
  }
}
struct Rate {
  U sid, nid, fmt, cents;
  Bits roles;
};
vector<vector<Rate>> rates;
void loadRates() {
  Input f("rates");
  rates.resize(codes.size());
  while (f.next()) {
    U c = f.number(), sid = f.number(), nid = f.number();
    Rate r{sid, nid, f.number(), f.number(), f.number<Bits>()};
    if (nid < masks.size() && sid < schedules.size() && !schedules[sid].empty())
      rates.at(c).push_back(r);
  }
}
void add(string &s, U n) {
  char buf[12];
  s.append(buf, to_chars(buf, buf + 12, n).ptr);
}
void writeGz(fs::path path, const string &s) {
  require(s.size() < INT_MAX);
  gzFile f = gzopen(path.c_str(), "wb1");
  require(f && gzwrite(f, s.data(), s.size()) == int(s.size()) &&
          gzclose(f) == Z_OK);
}
struct Block {
  string body = "{", index;
  U rows = 0, count = 0;
  void flush(U state, U id) {
    if (!count)
      return;
    require(fs::space(dest).available > 500000000000ULL);
    body += "}";
    writeGz(dest / names[state] / ("part-" + to_string(id) + ".json.gz"), body);
    body = "{";
    rows = count = 0;
  }
};
struct Hash {
  size_t operator()(const Bundle *b) const { return b->hash; }
};
struct Same {
  bool operator()(const Bundle *a, const Bundle *b) const {
    return a == b || a->ids == b->ids;
  }
};
struct Slice {
  unordered_map<const Bundle *, U, Hash, Same> groups;
  unordered_map<string, U> links;
  string ids = "[", files = "[", prices = "[";
  U rows = 0;
  void emit(const Bundle *b, U fmt, U cents, const string &mask) {
    auto [it, fresh] = groups.emplace(b, groups.size());
    if (fresh) {
      if (it->second)
        ids += ",";
      ids += "[";
      U prev = 0;
      for (auto pid : b->ids) {
        add(ids, pid - prev);
        ids += ",";
        prev = pid;
      }
      ids.back() = ']';
    }
    auto [ref, newmask] = links.emplace(mask, links.size());
    if (newmask) {
      if (ref->second)
        files += ",";
      files += "\"" + mask + "\"";
    }
    if (rows++)
      prices += ",";
    add(prices, it->second);
    prices += ",";
    add(prices, ref->second);
    prices += ",";
    add(prices, fmt);
    prices += ",";
    add(prices, cents);
  }
  void save(Block &block, U state, U &part, const string &code) {
    if (!rows)
      return;
    if (block.count++)
      block.body += ",";
    string key = "\"" + code + "\":";
    block.index += key + to_string(part) + ",";
    block.body += key + "[";
    block.body += ids;
    block.body += "],";
    block.body += files;
    block.body += "],";
    block.body += prices;
    block.body += "]]";
    block.rows += rows;
    if (block.rows >= 40000 || block.count >= 512 ||
        block.body.size() > 4000000) {
      block.flush(state, part);
      part += workers;
    }
  }
  static constexpr U workers = 12;
};
// Shift away trailing zero words. The browser restores the exact disclosure
// bitset.
string encode(const Mask &m) {
  U lo = 0, hi = words;
  while (lo < hi && !m[lo])
    lo++;
  if (lo == hi)
    return "";
  while (!m[hi - 1])
    hi--;
  string s = to_string(lo * 64) + ".";
  do {
    char buf[16];
    auto end = to_chars(buf, buf + 16, m[--hi], 16).ptr;
    if (s.back() != '.')
      s.append(buf + 16 - end, '0');
    s.append(buf, end);
  } while (hi > lo);
  return s;
}
array<array<Block, states>, Slice::workers> blocks;
void worker(U id) {
  auto &out = blocks[id];
  array<U, states> parts;
  parts.fill(id);
  vector<U> active(lists.size()), used;
  vector<Mask> merged;
  for (U c = id; c < rates.size(); c += Slice::workers) {
    auto &v = rates[c];
    sort(v.begin(), v.end(), [](const Rate &a, const Rate &b) {
      return tie(a.cents, a.fmt, a.roles, a.nid, a.sid) <
             tie(b.cents, b.fmt, b.roles, b.nid, b.sid);
    });
    array<Slice, states> slices;
    unordered_map<U, string> cache;
    for (size_t i = 0; i < v.size();) {
      auto first = v[i];
      used.clear();
      merged.clear();
      // Union source files only for identical prices, formats, roles and
      // provider lists.
      do {
        auto r = v[i++];
        for (auto lid : schedules[r.sid]) {
          auto &n = active[lid];
          if (!n) {
            used.push_back(lid);
            n = r.nid;
          } else if (n != r.nid) {
            if (n < masks.size()) {
              merged.push_back(masks[n]);
              n = masks.size() + merged.size() - 1;
            }
            auto &m = merged[n - masks.size()];
            for (U j = 0; j < words; j++)
              m[j] |= masks[r.nid][j];
          }
        }
      } while (i < v.size() && v[i].cents == first.cents &&
               v[i].fmt == first.fmt && v[i].roles == first.roles);
      for (auto lid : used) {
        U n = active[lid];
        active[lid] = 0;
        const auto &bundles = eligible(lid, first.roles);
        if (bundles.empty())
          continue;
        string tmp;
        const string *s;
        if (n < masks.size()) {
          auto [it, fresh] = cache.try_emplace(n);
          if (fresh)
            it->second = encode(masks[n]);
          s = &it->second;
        } else {
          tmp = encode(merged[n - masks.size()]);
          s = &tmp;
        }
        if (!s->empty())
          for (const auto &b : bundles)
            slices[b.state].emit(&b, first.fmt, first.cents, *s);
      }
    }
    for (U s = 0; s < states; s++)
      slices[s].save(out[s], s, parts[s], codes[c]);
    if (c % 500 == 0)
      cerr << c << " " << codes[c] << endl;
  }
  for (U s = 0; s < states; s++)
    out[s].flush(s, parts[s]);
}
int main(int argc, char **argv) {
  require(argc == 4);
  src = argv[1];
  dest = argv[2];
  string a;
  ifstream st(src / "states"), co(src / "codes");
  while (st >> a)
    names.push_back(a);
  while (co >> a)
    codes.push_back(a);
  require(names.size() == states && !codes.empty());
  loadProviders();
  cerr << "Providers ready\n";
  loadMasks(string(argv[3]) == "aetna");
  loadRates();
  cerr << "Prices ready\n";
  vector<thread> pool;
  for (U i = 0; i < Slice::workers; i++)
    pool.emplace_back(worker, i);
  for (auto &t : pool)
    t.join();
  for (U s = 0; s < states; s++) {
    string index = "{";
    for (auto &w : blocks)
      index += w[s].index;
    require(index.size() > 1);
    index.back() = '}';
    writeGz(dest / names[s] / "index.json.gz", index);
  }
}
