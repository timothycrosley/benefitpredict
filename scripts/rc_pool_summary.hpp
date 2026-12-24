// Second pass over the private, sorted summary runs created in rc_pool.cpp.
// Only weighted medians depend on both sources. Marketplace rows stay in
// their original release and are not replicated in the workplace objects.
using Series = vector<Point>;
using Table = array<map<string, string>, 5>;
const vector<string> kinds = {"negotiated", "fee", "facility", "derived",
                              "daily"};
vector<array<vector<string>, 5>> names;
array<vector<string>, 5> labels;

void directories() {
  names.resize(states.size());
  for (U k = 0; k < 5; k++) {
    ifstream f(work / (payers[k] + ".labels"));
    U i;
    string txt;
    labels[k].resize(6273);
    while (f >> i) {
      getline(f, txt);
      labels[k].at(i) = txt.substr(1);
    }
    for (U s = 0; s < states.size(); s++) {
      ifstream g(work / (states[s] + "-" + payers[k] + ".names"));
      while (getline(g, txt))
        names[s][k].push_back(txt.substr(1, txt.size() - 2));
      check(g.eof());
    }
  }
}
string witness(const Point &p) {
  auto e = p.freq.example;
  string label = labels.at(e.payer).at(e.net);
  check(!label.empty());
  return "[" + to_string(p.price) + ",\"" + states.at(e.state) + "\",\"" +
         payers.at(e.payer) + "\"," + label + "," + to_string(e.fmt) + ",\"" +
         to_string(e.county + 100000).substr(1) + "\",\"" + codes.at(e.code) +
         "\"," + names.at(e.state)[e.payer].at(e.pid) + "]";
}
string median(N twice) {
  return to_string(twice / 2) + (twice % 2 ? ".5" : "");
}
void summarize(Table &data, const string &region, const Series &rows,
               U samples) {
  for (size_t i = 0; i < rows.size();) {
    U kind = rows[i].kind;
    size_t start = i;
    N total = 0, staff = 0;
    array<N, 81> bins{};
    do {
      const auto &p = rows[i++];
      if (p.freq.employer)
        bins.at(floor(log10(double(p.price)) * 8)) += p.freq.employer;
      total += p.freq.employer + p.freq.market;
      staff += p.freq.employer;
    } while (i < rows.size() && rows[i].kind == kind);
    if (!staff)
      continue;
    // The examples include both endpoints and records spread across the
    // distribution. Never calculate statistics from this selection.
    N mid = 0, wmid = 0, n = 0, w = 0, next = 0;
    string examples = "[";
    U sample = 0;
    for (size_t j = start; j < i; ++j) {
      const auto &p = rows[j];
      N amt = p.freq.employer + p.freq.market;
      for (U d = 0; d < 2; d++) {
        N rank = (total - d) / 2, wrank = (staff - d) / 2;
        if (n <= rank && n + amt > rank)
          mid += p.price;
        if (w <= wrank && w + p.freq.employer > wrank)
          wmid += p.price;
      }
      n += amt;
      w += p.freq.employer;
      if (w > next && sample < samples) {
        if (sample)
          examples += ",";
        examples += witness(p);
        do {
          sample++;
          next = (staff - 1) * sample / (samples - 1);
        } while (sample < samples && next < w);
      }
    }
    string h = "{";
    for (U b = 0; b < bins.size(); b++)
      if (bins[b])
        h += "\"" + to_string(b) + "\":" + to_string(bins[b]) + ",";
    h.back() = '}';
    check(mid && wmid && sample == samples);
    data.at(kind)[region] = "[" + to_string(staff) + "," + median(wmid) + "," +
                            to_string(total - staff) + "," + median(mid) + "," +
                            h + "," + examples + "]]";
  }
}
void emit(const Table &data, string key) {
  string out = "{";
  for (U k = 0; k < 5; k++) {
    if (data[k].empty())
      continue;
    if (out.size() > 1)
      out += ",";
    out += "\"" + kinds[k] + "\":{";
    for (auto &[name, value] : data[k])
      out += "\"" + name + "\":" + value + ",";
    out.back() = '}';
  }
  if (out.size() == 1)
    return;
  out += "}";
  auto file = output / (key + ".json.gz");
  gzFile f = gzopen(file.c_str(), "wb6");
  check(f);
  check(gzwrite(f, out.data(), out.size()) == int(out.size()) &&
        gzclose(f) == Z_OK);
}
struct Cursor {
  ifstream in;
  Cursor(string path) : in(work / path, ios::binary) { check(in.good()); }
  U read(Series &rows) {
    U id, n;
    in.read((char *)&id, 4);
    in.read((char *)&n, 4);
    check(in.good());
    rows.resize(n);
    in.read((char *)rows.data(), rows.size() * sizeof(Point));
    check(in.good());
    return id;
  }
};
void render() {
  directories();
  fs::create_directories(output / "county");
  fs::create_directories(output / "rates");
  vector<Cursor> inputs;
  for (auto &abbr : states) {
    inputs.emplace_back(abbr + ".dist");
    Cursor local(abbr + ".local");
    Series rows;
    while (local.in.peek() != EOF) {
      U id = local.read(rows);
      Table data;
      summarize(data, "local", rows, 18);
      emit(data, "county/" + to_string(100000 + id).substr(1));
    }
  }
  cerr << "counties complete\n";
  for (U batch = 0; batch < codes.size(); batch += 32) {
    U end = min(U(codes.size()), batch + 32);
    vector<vector<Series>> jobs(end - batch, vector<Series>(states.size()));
    for (U s = 0; s < states.size(); s++)
      for (U i = batch; i < end; i++)
        check(inputs[s].read(jobs[i - batch][s]) == (i + 1) % codes.size());
#pragma omp parallel for schedule(dynamic) num_threads(10)
    for (U i = batch; i < end; i++) {
      U id = (i + 1) % codes.size();
      Table data;
      Series national;
      auto &group = jobs[i - batch];
      for (U s = 0; s < states.size(); s++) {
        const auto &r = group[s];
        summarize(data, states[s], r, id ? 5 : 24);
        national.insert(national.end(), r.begin(), r.end());
      }
      sort(national.begin(), national.end(),
           [](const Point &a, const Point &b) {
             return tie(a.kind, a.price, a.freq.example.state) <
                    tie(b.kind, b.price, b.freq.example.state);
           });
      summarize(data, "US", national, 32);
      emit(data, "rates/" + codes[id]);
    }
    if (!(batch % 1024))
      cerr << "rendered " << batch << endl;
  }
}
