// Stl::TracedPriorityQueue must behave like Core::TracedPriorityQueue, except for the order of
// items with equal priority.
#include "check.hh"

#include <map>
#include <memory>
#include <random>
#include <stdexcept>
#include <vector>

#include "PriorityQueue.hh"
#include "StlTracedPriorityQueue.hh"

// like the hypotheses in Translation.cc
struct State {
    unsigned int pos;
    const int *history;
    bool operator==(const State &s) const { return pos == s.pos && history == s.history; }
    struct Hash {
        size_t operator()(const State &s) const {
            return reinterpret_cast<size_t>(s.history) ^ size_t(s.pos);
        }
    };
};

struct Hyp {
    State state;
    double score; // low is good
    std::shared_ptr<int> trace;

    struct KeyFunction {
        const State &operator()(const Hyp &h) const { return h.state; }
    };
    struct PriorityFunction {
        bool operator()(const Hyp &a, const Hyp &b) const { return a.score < b.score; }
    };
};

typedef Core::TracedPriorityQueue<Hyp, State, Hyp::KeyFunction, Hyp::PriorityFunction, State::Hash> Old;
typedef Stl::TracedPriorityQueue<Hyp, State, Hyp::KeyFunction, Hyp::PriorityFunction, State::Hash> New;

static const int histories[1000] = {};

static Hyp hyp(unsigned int key, double score, int id = 0) {
    Hyp h;
    h.state.pos = key % 7;
    h.state.history = histories + key / 7;
    h.score = score;
    h.trace = std::make_shared<int>(id);
    return h;
}

// If nScores is small then there are many ties.  Therefore the two queues are only compared if
// the scores differ, and otherwise each one with a simple model.
static void testRandom(unsigned int seed, unsigned int nKeys, unsigned int nScores, unsigned int popRate) {
    std::mt19937 random(seed);
    const bool hasTies = nScores != 0;
    Old old;
    New stl;
    std::map<unsigned int, Hyp> model;

    for (int step = 0; step < 40000; ++step) {
        const unsigned int action = random() % 1000;
        if (action == 0) {
            old.clear();
            stl.clear();
            model.clear();
        } else if (action < popRate) {
            if (!model.empty()) {
                const Hyp top = stl.top();
                const unsigned int key = top.state.pos + 7 * (top.state.history - histories);
                CHECK(model.count(key));
                CHECK(model[key].trace == top.trace);
                CHECK(old.top().score == top.score);
                if (hasTies) {
                    // go on with the same content in both queues
                    old.clear();
                    model.erase(key);
                    for (std::map<unsigned int, Hyp>::const_iterator i = model.begin(); i != model.end(); ++i)
                        old.insert(i->second);
                } else {
                    CHECK(old.top().trace == top.trace);
                    old.pop();
                    model.erase(key);
                }
                stl.pop();
                CHECK(!stl.contains(top.state));
            }
        } else {
            const unsigned int key = random() % nKeys;
            const Hyp h = hyp(key, hasTies ? random() % nScores : random() + step / 1e6, step);
            const bool isNew = !model.count(key);
            const bool isExpected = isNew || h.score < model[key].score;
            CHECK(stl.contains(h.state) == !isNew);
            if (isNew && action % 2) {
                old.insert(h);
                stl.insert(h);
            } else {
                CHECK(old.insertOrRelax(h) == isExpected);
                CHECK(stl.insertOrRelax(h) == isExpected);
            }
            if (isExpected) model[key] = h;
        }
        CHECK(stl.empty() == model.empty());
        CHECK(stl.empty() == old.empty());
        CHECK(stl.size() == model.size() + 1);
        CHECK(stl.size() == old.size());
        if (!model.empty()) CHECK(stl.top().score == old.top().score);
    }

    double last = -1;
    for (; !model.empty(); stl.pop()) {
        const Hyp &top = stl.top();
        const unsigned int key = top.state.pos + 7 * (top.state.history - histories);
        CHECK(top.score >= last);
        CHECK(model.count(key) && model[key].trace == top.trace);
        last = top.score;
        model.erase(key);
    }
    CHECK(stl.empty());
}

static void testEqualPriority() {
    New queue;
    const Hyp first = hyp(1, 5.0);
    CHECK(queue.insertOrRelax(first));
    CHECK(!queue.insertOrRelax(hyp(1, 5.0)));
    CHECK(!queue.insertOrRelax(hyp(1, 6.0)));
    CHECK(queue.top().trace == first.trace);

    // the last one comes out first
    for (unsigned int key = 2; key < 100; ++key) queue.insert(hyp(key, 5.0, key));
    for (unsigned int key = 99; key >= 2; --key) {
        CHECK(*queue.top().trace == int(key));
        queue.pop();
    }
    CHECK(queue.top().trace == first.trace);
}

static void testOutdatedEntries() {
    New queue;
    CHECK(queue.empty());
    CHECK(queue.size() == 1);
    for (int score = 10; score > 0; --score) CHECK(queue.insertOrRelax(hyp(1, score, score)));
    queue.insert(hyp(2, 5.5, 100));
    CHECK(queue.size() == 3);
    CHECK(*queue.top().trace == 1);
    queue.pop();
    CHECK(*queue.top().trace == 100);
    CHECK(queue.size() == 2);

    // a key can come back while outdated entries for it are still there
    CHECK(queue.insertOrRelax(hyp(1, 8.0, 101)));
    CHECK(*queue.top().trace == 100);
    queue.pop();
    CHECK(*queue.top().trace == 101);
    CHECK(!queue.empty());
    queue.pop();
    CHECK(queue.empty());
    CHECK(queue.size() == 1);

    // entries from before clear() do not matter
    queue.insert(hyp(1, 3.0, 1));
    CHECK(queue.insertOrRelax(hyp(1, 2.0, 2)));
    queue.clear();
    CHECK(queue.empty());
    queue.insert(hyp(1, 4.0, 3));
    CHECK(*queue.top().trace == 3);
    queue.pop();
    CHECK(queue.empty());
}

static void testCopyAndRelease() {
    New queue;
    const Hyp a = hyp(1, 2.0), b = hyp(1, 1.0), c = hyp(2, 3.0);
    CHECK(queue.insertOrRelax(a));
    CHECK(queue.insertOrRelax(b));
    New copy(queue);
    queue.insert(c);
    copy.pop();
    CHECK(copy.empty());
    CHECK(queue.top().trace == b.trace);
    queue.pop();
    CHECK(queue.top().trace == c.trace);
    copy = queue;
    queue.clear();
    CHECK(copy.top().trace == c.trace);
    copy.clear();
    CHECK(a.trace.use_count() == 1);
    CHECK(b.trace.use_count() == 1);
    CHECK(c.trace.use_count() == 1);
}

#ifndef RELEASE // which switches off the preconditions
template <class F>
static bool isRefused(F f) {
    try {
        f();
    } catch (const std::logic_error&) {
        return true;
    }
    return false;
}

static void testPreconditions() {
    New queue;
    CHECK(isRefused([&] { queue.top(); }));
    CHECK(isRefused([&] { queue.pop(); }));
    queue.insert(hyp(1, 1.0));
    CHECK(isRefused([&] { queue.insert(hyp(1, 0.5)); }));
    CHECK(queue.size() == 2);
}
#endif

int main() {
    for (unsigned int seed = 1; seed <= 3; ++seed) {
        testRandom(seed, 5000, 0, 100);
        testRandom(seed, 5000, 0, 450);
        testRandom(seed, 20, 0, 300);
        testRandom(seed, 30, 4, 300);
        testRandom(seed, 200, 50, 400);
    }
    testEqualPriority();
    testOutdatedEntries();
    testCopyAndRelease();
#ifndef RELEASE
    testPreconditions();
#endif
    return 0;
}
