// Stl::Obstack must store the same sequences as Core::Obstack, and never move them.
#include "check.hh"

#include <random>
#include <stdexcept>
#include <string>
#include <type_traits>
#include <vector>

#include "Obstack.hh"
#include "StlObstack.hh"

typedef unsigned int Token;
typedef std::vector<Token> Tokens;

static_assert(!std::is_copy_constructible<Stl::Obstack<Token> >::value, "must not be copied");
static_assert(!std::is_copy_assignable<Stl::Obstack<Token> >::value, "must not be copied");

static size_t randomLength(std::mt19937 &random) {
    switch (random() % 1000) {
    case 0:  return random() % 20000; // often longer than a chunk
    case 1:  return 4090 + random() % 10;
    default: return random() % 11;
    }
}

static void testRandom(unsigned int seed) {
    std::mt19937 random(seed);
    Core::Obstack<Token> old;
    Stl::Obstack<Token> stl;
    std::vector<Tokens> expected; // including the final zero
    std::vector<const Token*> inOld, inStl;

    for (int step = 0; step < 30000; ++step) {
        const unsigned int action = random() % 10000;
        if (action == 0) {
            old.clear();
            stl.clear();
            expected.clear();
            inOld.clear();
            inStl.clear();
        } else if (action < 1000) {
            const Token token = random();
            expected.push_back(Tokens(1, token));
            inOld.push_back(old.add(token));
            inStl.push_back(stl.add(token));
        } else if (action < 2000 && !expected.empty()) {
            // a part of a sequence that is already stored
            const size_t source = random() % expected.size();
            const size_t end = random() % (expected[source].size() + 1);
            const size_t begin = random() % (end + 1);
            Tokens tokens(expected[source].begin() + begin, expected[source].begin() + end);
            tokens.push_back(0);
            expected.push_back(tokens);
            inOld.push_back(old.add0(inOld[source] + begin, inOld[source] + end));
            inStl.push_back(stl.add0(inStl[source] + begin, inStl[source] + end));
        } else {
            Tokens tokens(randomLength(random));
            for (size_t i = 0; i < tokens.size(); ++i) tokens[i] = random();
            inOld.push_back(old.add0(tokens.data(), tokens.data() + tokens.size()));
            inStl.push_back(stl.add0(tokens.data(), tokens.data() + tokens.size()));
            tokens.push_back(0);
            expected.push_back(tokens);
        }
    }
    CHECK(!expected.empty());
    for (size_t i = 0; i < expected.size(); ++i) {
        CHECK(Tokens(inOld[i], inOld[i] + expected[i].size()) == expected[i]);
        CHECK(Tokens(inStl[i], inStl[i] + expected[i].size()) == expected[i]);
    }
}

static void testEmptySequences() {
    Stl::Obstack<Token> obstack;
    obstack.clear();
    const Token *a = obstack.add0(0, 0);
    const Token *b = obstack.add0(0, 0);
    CHECK(a != b);
    CHECK(*a == 0 && *b == 0);
}

static void testChunkBoundaries() {
    // around the capacity of a chunk, starting with an empty and with a used one
    for (size_t length = 4090; length < 4100; ++length) {
        for (size_t used = 0; used < 3; ++used) {
            Stl::Obstack<Token> obstack;
            std::vector<const Token*> before;
            for (Token i = 0; i < used; ++i) before.push_back(obstack.add(i + 7));
            const Tokens tokens(length, 5);
            const Token *stored = obstack.add0(tokens.data(), tokens.data() + length);
            const Token *after = obstack.add(6);
            CHECK(Tokens(stored, stored + length) == tokens);
            CHECK(stored[length] == 0);
            CHECK(*after == 6);
            for (Token i = 0; i < used; ++i) CHECK(*before[i] == i + 7);
        }
    }
}

#ifndef RELEASE // which switches off the preconditions
static void testWrongRange() {
    Stl::Obstack<Token> obstack;
    const Token tokens[2] = {1, 2};
    bool isThrown = false;
    try {
        obstack.add0(tokens + 1, tokens);
    } catch (const std::logic_error&) {
        isThrown = true;
    }
    CHECK(isThrown);
}
#endif

// Counts its instances and can refuse to be copied.
struct Counted {
    static int instances, copiesLeft;
    std::string value;

    Counted() { ++instances; }
    explicit Counted(const std::string &v) : value(v) { ++instances; }
    Counted(const Counted &c) : value(c.value) {
        if (copiesLeft == 0) throw std::runtime_error("no more copies");
        --copiesLeft;
        ++instances;
    }
    ~Counted() { --instances; }
};
int Counted::instances = 0;
int Counted::copiesLeft = -1; // unlimited

static void testDestructorsAndExceptions() {
    const std::string text = "too long to be stored inside of the string object";
    {
        const std::vector<Counted> source(5, Counted(text));
        Stl::Obstack<Counted> obstack;
        std::vector<const Counted*> stored;
        for (int i = 0; i < 3000; ++i) {
            const Counted *begin = source.data();
            // every seventh time copying fails in the middle, also when a new chunk was needed
            Counted::copiesLeft = (i % 7 == 0) ? i % 5 : -1;
            try {
                stored.push_back(obstack.add0(begin, begin + 5));
                CHECK(i % 7 != 0);
            } catch (const std::runtime_error&) {
                CHECK(i % 7 == 0);
            }
        }
        Counted::copiesLeft = -1;
        CHECK(stored.size() == 3000 - 429);
        for (size_t i = 0; i < stored.size(); ++i) {
            for (int j = 0; j < 5; ++j) CHECK(stored[i][j].value == text);
            CHECK(stored[i][5].value.empty());
        }
        CHECK(Counted::instances > 5);
        obstack.clear();
        CHECK(Counted::instances == 5);
        CHECK(obstack.add(source[0])->value == text);
        CHECK(Counted::instances == 6);
    }
    CHECK(Counted::instances == 0);
}

int main() {
    for (unsigned int seed = 1; seed <= 10; ++seed) testRandom(seed);
    testEmptySequences();
    testChunkBoundaries();
#ifndef RELEASE
    testWrongRange();
#endif
    testDestructorsAndExceptions();
    return 0;
}
