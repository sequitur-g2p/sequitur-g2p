// Compares Stl::PriorityQueue with Core::PriorityQueue.
#include "PriorityQueue.hh"
#include "StlPriorityQueue.hh"
#include "check.hh"

#include <algorithm>
#include <functional>
#include <memory>
#include <random>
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

typedef Core::PriorityQueue<Hyp, Hyp::PriorityFunction> OldQueue;
typedef Stl::PriorityQueue<Hyp, Hyp::PriorityFunction> NewQueue;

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

template <class Queue>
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

template <class Queue>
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

typedef std::vector<std::pair<double, int> > Items;

// The order of items with equal scores is unspecified, so they are compared as a sorted group.
// The last group is complete only if the queues have been emptied.
static void checkSameItems(Items& a, Items& b) {
    std::sort(a.begin(), a.end());
    std::sort(b.begin(), b.end());
    CHECK(a == b);
    a.clear();
    b.clear();
}

// With few different scores there are many ties.
static void testRandom(unsigned int seed, int nOperations, unsigned int nScores, unsigned int insertPercent) {
    std::mt19937 random(seed);
    OldQueue oldQueue;
    NewQueue newQueue;
    Items oldItems, newItems;
    for (int i = 0; i < nOperations; ++i) {
        const unsigned int operation = random() % 100;
        if (operation < insertPercent) {
            const Hyp next = hyp(i, random() % nScores);
            oldQueue.insert(next);
            newQueue.insert(next);
        } else if (!oldQueue.empty()) {
            CHECK(newQueue.top().score == oldQueue.top().score);
            CHECK(*newQueue.top().trace == newQueue.top().id);
            oldItems.push_back(std::make_pair(oldQueue.top().score, oldQueue.top().id));
            newItems.push_back(std::make_pair(newQueue.top().score, newQueue.top().id));
            oldQueue.pop();
            newQueue.pop();
        }
        CHECK(newQueue.size() == oldQueue.size());
        CHECK(newQueue.empty() == oldQueue.empty());
        if (oldQueue.empty())
            checkSameItems(oldItems, newItems);
        if (random() % 5000 == 0) {
            oldQueue.clear();
            newQueue.clear();
            CHECK(newQueue.empty());
            // which of several equal items were still in the queue may differ
            oldItems.clear();
            newItems.clear();
        }
    }
    while (!oldQueue.empty()) {
        CHECK(newQueue.top().score == oldQueue.top().score);
        oldItems.push_back(std::make_pair(oldQueue.top().score, oldQueue.top().id));
        newItems.push_back(std::make_pair(newQueue.top().score, newQueue.top().id));
        oldQueue.pop();
        newQueue.pop();
    }
    CHECK(newQueue.empty());
    checkSameItems(oldItems, newItems);
}

// Items that have left the queue must not be kept alive by it.
static void testRelease() {
    NewQueue queue;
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
    NewQueue queue;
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
    NewQueue queue;
    queue.insert(hyp(1, 1.0));
    for (int i = 0; i < 100; ++i)
        queue.insert(queue.top());
    CHECK(queue.size() == 101);
    for (; !queue.empty(); queue.pop())
        CHECK(queue.top().id == 1 && *queue.top().trace == 1);
}

static void testCopyAndMove() {
    NewQueue queue;
    for (int i = 0; i < 10; ++i)
        queue.insert(hyp(i, i));
    NewQueue copy(queue);
    queue.pop();
    CHECK(copy.size() == 10 && copy.top().id == 0);
    CHECK(queue.size() == 9 && queue.top().id == 1);
    NewQueue moved(std::move(copy));
    CHECK(moved.size() == 10 && moved.top().id == 0);
    queue = moved;
    CHECK(queue.size() == 10 && moved.size() == 10);
}

struct ByRank {
    std::vector<int> rank;
    bool operator()(int a, int b) const { return rank[a] < rank[b]; }
};

static void testPriorityFunction() {
    Core::PriorityQueue<int> oldQueue;
    Stl::PriorityQueue<int> newQueue;
    for (int i : {2, 3, 1}) {
        oldQueue.insert(i);
        newQueue.insert(i);
    }
    CHECK(oldQueue.top() == 1);
    CHECK(newQueue.top() == 1);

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
    testEmpty<OldQueue>();
    testEmpty<NewQueue>();
    testOrder<OldQueue>();
    testOrder<NewQueue>();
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
