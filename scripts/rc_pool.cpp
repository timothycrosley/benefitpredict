// Aggregate exact integer-cent frequencies, not averages of market medians.
// Input blocks use rc_pack.cpp's fixed numeric grammar and price/format order.
#include "rc_reader.hpp"
const vector<string> payers = {"cigna", "uhc", "bcbs", "aetna", "pilot"};
vector<string> states, codes;
unordered_map<string, U> ids;
fs::path work, web, output;
struct Example {
  U pid;
  uint16_t county, code, net, fmt;
  uint8_t payer, state;
};
struct Count {
  N employer = 0, market = 0;
  Example example = {};
};
struct Point {
  U price, kind;
  Count freq;
};
using Bag = unordered_map<N, Count>;
const N scale = N(1) << 32;
void add(Count &a, const Count &b) {
  if (b.employer && (!a.employer || a.employer < b.employer))
    a.example = b.example;
  a.employer += b.employer;
  a.market += b.market;
}
using Buckets = unordered_map<U, Bag>;
void writeBag(ofstream &out, U key, Bag &bag) {
  vector<Point> rows;
  rows.reserve(bag.size());
  for (auto &[k, f] : bag)
    rows.push_back({U(k), U(k / scale), f});
  sort(rows.begin(), rows.end(), [](auto &a, auto &b) {
    return tie(a.kind, a.price) < tie(b.kind, b.price);
  });
  U n = rows.size();
  out.write((char *)&key, sizeof(key));
  out.write((char *)&n, sizeof(n));
  out.write((char *)rows.data(), sizeof(Point) * n);
  check(out.good());
}
struct Builder {
  U state;
  string abbr;
  vector<vector<Point>> byCode;
  Buckets counties;
  Builder(U s) : state(s), abbr(states.at(s)), byCode(codes.size()) {}
  void market() {
    ifstream in(work / (abbr + ".tsv"));
    check(in.good());
    string line;
    while (getline(in, line)) {
      Reader r(line);
      U code = r.num();
      r.take('\t');
      U kind = r.num();
      r.take('\t');
      U county = r.num();
      r.take('\t');
      U cents = r.num();
      check(kind < 4 && code && county && cents);
      byCode.at(code).push_back({cents, kind, {0, 1, {}}});
      counties[county][kind * scale + cents].market++;
    }
    check(in.eof());
  }
  void pilot() {
    ifstream in(work / (abbr + ".pilot"));
    check(in.good());
    U code, pid, net, county, cents;
    while (in >> code >> pid >> net >> county >> cents) {
      Count f{1,
              0,
              {pid, uint16_t(county), uint16_t(code), uint16_t(net), 0, 4,
               uint8_t(state)}};
      byCode.at(code).push_back({cents, 0, f});
      add(counties[county][cents], f);
    }
    check(in.eof());
  }
  void carrier(U k) {
    string payer = payers[k];
    vector<U> kinds(65536, 99), county;
    ifstream meta(work / payer), dir(work / (abbr + "-" + payer));
    U fmt, kind, c;
    while (meta >> fmt >> kind)
      kinds.at(fmt) = kind;
    while (dir >> c)
      county.push_back(c);
    check(meta.eof() && dir.eof());
    vector<Bag *> buckets;
    for (auto fips : county)
      buckets.push_back(&counties[fips]);
    vector<unsigned char> seen(county.size());
    vector<U> unique;
    vector<fs::path> paths;
    for (auto &entry : fs::directory_iterator(web / "expanded" / payer / abbr))
      if (entry.path().filename().string().starts_with("part-"))
        paths.push_back(entry.path());
    sort(paths.begin(), paths.end());
    for (auto &path : paths) {
      string body = inflateFile(path);
      Reader r(body);
      r.take('{');
      do {
        r.take('"');
        U code = ids.at(r.token('"'));
        r.take(':');
        r.take('[');
        r.take('[');
        vector<vector<U>> bundles;
        do {
          r.take('[');
          U pid = 0;
          auto &b = bundles.emplace_back();
          do {
            pid += r.num();
            check(pid < county.size());
            b.push_back(pid);
          } while (r.pop(','));
          r.take(']');
        } while (r.pop(','));
        r.take(']');
        r.take(',');
        r.take('[');
        // Keep a real example filing for each witness. Other memberships remain
        // available through the source block when filtering a particular
        // network.
        vector<U> networks;
        do {
          r.take('"');
          U shift = r.num();
          r.take('.');
          auto hex = r.token('"');
          while (hex.back() == '0') {
            shift += 4;
            hex.pop_back();
            check(!hex.empty());
          }
          char last = hex.back();
          U nibble = last <= '9' ? last - '0' : last - 'a' + 10;
          networks.push_back(shift + countr_zero(nibble) + 1);
        } while (r.pop(','));
        r.take(']');
        r.take(',');
        r.take('[');
        U prev = 0, term = 0;
        Count freq;
        auto finish = [&]() {
          if (!prev)
            return;
          byCode.at(code).push_back({prev, kinds[term], freq});
          for (auto pid : unique)
            seen[pid] = 0;
          unique.clear();
          freq = {};
        };
        do {
          U b = r.num();
          r.take(',');
          U net = networks.at(r.num());
          r.take(',');
          U f = r.num();
          r.take(',');
          U cents = r.num();
          if (cents != prev || f != term) {
            finish();
            prev = cents;
            term = f;
          }
          U type = kinds.at(f);
          check(type < 5 && prev);
          for (auto pid : bundles.at(b))
            if (!seen[pid]) {
              seen[pid] = 1;
              unique.push_back(pid);
              Example e{pid,           uint16_t(county[pid]), uint16_t(code),
                        uint16_t(net), uint16_t(f),           uint8_t(k),
                        uint8_t(state)};
              if (!freq.employer)
                freq.example = e;
              freq.employer++;
              Count &local = (*buckets[pid])[type * scale + cents];
              if (!local.employer)
                local.example = e;
              local.employer++;
            }
        } while (r.pop(','));
        finish();
        r.take(']');
        r.take(']');
      } while (r.pop(','));
      r.take('}');
      check(r.p == r.end);
    }
  }
  void run() {
    check(fs::space(work).available > 600000000000ULL);
    market();
    pilot();
    for (U k = 0; k < 4; ++k)
      carrier(k);
    ofstream local(work / (abbr + ".local"), ios::binary),
        out(work / (abbr + ".dist"), ios::binary);
    for (auto &[id, bag] : counties)
      writeBag(local, id, bag);
    counties.clear();
    Bag total;
    for (U i = 1; i < byCode.size(); ++i) {
      Bag bag;
      for (auto &x : byCode[i])
        add(bag[x.kind * scale + x.price], x.freq);
      for (auto &[key, v] : bag)
        add(total[key], v);
      writeBag(out, i, bag);
      vector<Point>().swap(byCode[i]);
    }
    writeBag(out, 0, total);
    local.close();
    out.close();
    check(local.good() && out.good());
    cerr << abbr << " ready\n";
  }
};
#include "rc_pool_summary.hpp"
int main(int argc, char **argv) {
  check(argc == 5);
  work = argv[1];
  web = argv[2];
  output = argv[3];
  ifstream st(work / "states"), co(work / "codes");
  string s;
  while (st >> s)
    states.push_back(s);
  while (co >> s) {
    ids[s] = codes.size();
    codes.push_back(s);
  }
  check(states.size() == 51 && codes.size() < 65536);
  if (string(argv[4]) == "render") {
    render();
    return 0;
  }
  for (U i = 0; i < states.size(); i++)
    if (states[i] == argv[4]) {
      Builder(i).run();
      return 0;
    }
  return 1;
}
