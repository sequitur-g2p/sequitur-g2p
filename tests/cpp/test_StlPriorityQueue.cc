#include "StlPriorityQueue.hh"
#include "check.hh"

#include <algorithm>
#include <functional>
#include <memory>
#include <random>
#include <set>
#include <stdexcept>
#include <utility>
#include <vector>

// like Translator::NBestContext::Hyp
struct Hyp {
    int id;
    std::shared_ptr<int> trace;
    double score;

    struct PriorityFunction {
        bool operator()(const Hyp& a, const Hyp& b) const { return a.score < b.score; }
    };
};

typedef Stl::PriorityQueue<Hyp, Hyp::PriorityFunction> Queue;

static Hyp hyp(int id, double score) {
    Hyp result;
    result.id = id;
    result.trace = std::make_shared<int>(id);
    result.score = score;
    return result;
}

template <class Function>
static bool violatesContract(Function function) {
    try {
        function();
    } catch (const std::logic_error&) {
        return true;
    }
    return false;
}

static void testEmpty() {
    Queue queue;
    for (int i = 0; i < 2; ++i) {
        CHECK(queue.empty());
        CHECK(queue.size() == 0);
        CHECK(violatesContract([&] { queue.top(); }));
        CHECK(violatesContract([&] { queue.pop(); }));
        queue.clear();
        // the second time with a queue that has been used
        queue.insert(hyp(1, 1.0));
        CHECK(!queue.empty());
        CHECK(queue.size() == 1);
        CHECK(queue.top().id == 1);
        queue.pop();
    }
}

static void testOrder() {
    const double scores[] = {3, 1, 4, 1, 5, 9, 2, 6, 5, 3, 5};
    Queue queue;
    for (double score : scores)
        queue.insert(hyp(0, score));
    std::vector<double> sorted(std::begin(scores), std::end(scores));
    std::sort(sorted.begin(), sorted.end());
    for (double score : sorted) {
        CHECK(queue.top().score == score);
        queue.pop();
    }
    CHECK(queue.empty());
}

// Compares the queue with a sorted container.  With few different scores there are many ties,
// whose order is unspecified.
static void testRandom(unsigned int seed, int nOperations, unsigned int nScores, unsigned int insertPercent) {
    std::mt19937 random(seed);
    Queue queue;
    std::set<std::pair<double, int> > expected;
    for (int i = 0; i < nOperations || !expected.empty(); ++i) {
        // empty the queue at the end
        if (i < nOperations && random() % 100 < insertPercent) {
            const Hyp next = hyp(i, random() % nScores);
            queue.insert(next);
            expected.insert(std::make_pair(next.score, next.id));
        } else if (!expected.empty()) {
            const Hyp& top = queue.top();
            CHECK(top.score == expected.begin()->first);
            CHECK(*top.trace == top.id);
            CHECK(expected.erase(std::make_pair(top.score, top.id)) == 1);
            queue.pop();
        }
        if (random() % 5000 == 0) {
            queue.clear();
            expected.clear();
        }
        CHECK(queue.size() == expected.size());
        CHECK(queue.empty() == expected.empty());
    }
}

// Items that have left the queue must not be kept alive by it.
static void testRelease() {
    Queue queue;
    Hyp first = hyp(1, 1.0), second = hyp(2, 2.0);
    queue.insert(first);
    queue.insert(second);
    CHECK(first.trace.use_count() == 2);
    queue.pop();
    CHECK(first.trace.use_count() == 1);
    CHECK(second.trace.use_count() == 2);
    queue.clear();
    CHECK(second.trace.use_count() == 1);
}

static void testClearKeepsMemory() {
    Queue queue;
    for (int i = 0; i < 100; ++i)
        queue.insert(hyp(i, i));
    const Hyp* memory = &queue.top();
    for (int i = 0; i < 3; ++i) {
        queue.clear();
        queue.insert(hyp(0, 0.0));
        CHECK(&queue.top() == memory);
    }
}

static void testInsertOwnItem() {
    Queue queue;
    queue.insert(hyp(1, 1.0));
    for (int i = 0; i < 100; ++i)
        queue.insert(queue.top());
    CHECK(queue.size() == 101);
    for (; !queue.empty(); queue.pop())
        CHECK(queue.top().id == 1 && *queue.top().trace == 1);
}

static void testCopyAndMove() {
    Queue queue;
    for (int i = 0; i < 10; ++i)
        queue.insert(hyp(i, i));
    Queue copy(queue);
    queue.pop();
    CHECK(copy.size() == 10 && copy.top().id == 0);
    CHECK(queue.size() == 9 && queue.top().id == 1);
    Queue moved(std::move(copy));
    CHECK(moved.size() == 10 && moved.top().id == 0);
    queue = moved;
    CHECK(queue.size() == 10 && moved.size() == 10);
}

struct ByRank {
    std::vector<int> rank;
    bool operator()(int a, int b) const { return rank[a] < rank[b]; }
};

static void testPriorityFunction() {
    Stl::PriorityQueue<int> queue;
    for (int i : {2, 3, 1})
        queue.insert(i);
    CHECK(queue.top() == 1);

    const ByRank byRank = {{2, 0, 1}};
    Stl::PriorityQueue<int, ByRank> ranked(byRank);
    for (int i = 0; i < 3; ++i)
        ranked.insert(i);
    for (int expected : {1, 2, 0}) {
        CHECK(ranked.top() == expected);
        ranked.pop();
    }
}

int main() {
    testEmpty();
    testOrder();
    testRelease();
    testClearKeepsMemory();
    testInsertOwnItem();
    testCopyAndMove();
    testPriorityFunction();
    unsigned int seed = 0;
    for (unsigned int nScores : {1u, 3u, 100u, 1000000000u})
        for (unsigned int insertPercent : {30u, 50u, 70u})
            testRandom(++seed, 50000, nScores, insertPercent);
    return 0;
}
