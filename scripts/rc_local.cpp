// Read the actual release blocks. A billing location counts once for each
// network with at least one negotiated professional or institutional price.
#include "rc_reader.hpp"
#include <bitset>

int main(int argc, char **argv) {
  check(argc == 6);
  fs::path work = argv[1], web = argv[2];
  string payer = argv[3], state = argv[4];
  vector<U> county, kind(65536, 99), label(65536, 65536);
  ifstream fmt(work / payer), loc(work / (state + "-" + payer)), links(argv[5]);
  U f, t, n;
  while (fmt >> f >> t)
    kind.at(f) = t;
  while (loc >> n)
    county.push_back(n);
  while (links >> n >> t)
    label.at(n) = t;
  check(fmt.eof() && loc.eof() && links.eof());
  using Networks = bitset<4096>;
  vector<Networks> offices(county.size());
  size_t blocks = 0;
  for (auto &entry : fs::directory_iterator(web / "expanded" / payer / state)) {
    if (!entry.path().filename().string().starts_with("part-"))
      continue;
    string body = inflateFile(entry.path());
    Reader r(body);
    r.take('{');
    do {
      ++blocks;
      r.take('"');
      r.token('"');
      r.take(':');
      r.take('[');
      r.take('[');
      vector<vector<U>> groups;
      do {
        r.take('[');
        auto &group = groups.emplace_back();
        U pid = 0;
        do {
          pid += r.num();
          check(pid < county.size());
          group.push_back(pid);
        } while (r.pop(','));
        r.take(']');
      } while (r.pop(','));
      r.take(']');
      r.take(',');
      r.take('[');
      vector<Networks> masks;
      do {
        r.take('"');
        U bit = r.num() + 1;
        r.take('.');
        auto hex = r.token('"');
        auto &mask = masks.emplace_back();
        // File ids are 1-based. Preserve every filing, including secondary
        // memberships that aren't the representative label on the home chart.
        for (auto it = hex.rbegin(); it != hex.rend(); ++it, bit += 4) {
          U nibble = *it <= '9' ? *it - '0' : *it - 'a' + 10;
          check(nibble < 16);
          while (nibble) {
            mask.set(label.at(bit + countr_zero(nibble)));
            nibble &= nibble - 1;
          }
        }
        check(mask.any());
      } while (r.pop(','));
      r.take(']');
      r.take(',');
      r.take('[');
      vector<Networks> byGroup(groups.size());
      do {
        U g = r.num();
        r.take(',');
        U m = r.num();
        r.take(',');
        U basis = kind.at(r.num());
        r.take(',');
        check(r.num() > 0 && basis < 5);
        if (basis == 0 || basis == 2)
          byGroup.at(g) |= masks.at(m);
      } while (r.pop(','));
      for (U g = 0; g < groups.size(); g++)
        if (byGroup[g].any())
          for (auto pid : groups[g])
            offices[pid] |= byGroup[g];
      r.take(']');
      r.take(']');
    } while (r.pop(','));
    r.take('}');
    check(r.p == r.end);
  }
  map<pair<U, U>, U> counts;
  for (U pid = 0; pid < offices.size(); pid++)
    if (offices[pid].any())
      for (U i = 0; i < offices[pid].size(); i++)
        if (offices[pid][i])
          counts[{county[pid], i}]++;
  cout << blocks << "\n";
  for (auto &[key, count] : counts)
    cout << key.first << ' ' << key.second << ' ' << count << "\n";
}
