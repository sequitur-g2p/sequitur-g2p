// Compares StlUtility.hh with Types.hh and Utility.hh.
#include "StlUtility.hh"
#include "Types.hh"
#include "Utility.hh"
#include "check.hh"

#include <algorithm>
#include <cstdint>
#include <limits>
#include <random>
#include <unordered_map>
#include <utility>
#include <vector>

template <class T>
static void testLimits() {
    // std::min() and std::max() take references
    CHECK(std::max(Stl::Type<T>::max, T(0)) == Core::Type<T>::max);
    CHECK(std::min(Stl::Type<T>::min, T(0)) == Core::Type<T>::min);
    const T* addresses[] = {
        &Stl::Type<T>::max, &Stl::Type<T>::min, &Stl::Type<T>::epsilon, &Stl::Type<T>::delta
    };
    std::sort(addresses, addresses + 4);
    CHECK(std::unique(addresses, addresses + 4) == addresses + 4);
}

template <class T>
static void testInteger() {
    testLimits<T>();
    CHECK(Stl::Type<T>::epsilon == 0);
    CHECK(Stl::Type<T>::delta == 1);
}

template <class T>
static void testFloatingPoint() {
    testLimits<T>();
    CHECK(Stl::Type<T>::min == -Stl::Type<T>::max);
    CHECK(Stl::Type<T>::epsilon == Core::Type<T>::epsilon);
    CHECK(Stl::Type<T>::delta == Core::Type<T>::delta);
    CHECK(Stl::Type<T>::delta > 0);
}

static_assert(Stl::Type<u32>::max == 4294967295U, "must be a constant expression");
static_assert(Stl::Type<double>::min < 0, "must be a constant expression");

// like the search for multigrams in Translation.cc
static void testTie() {
    typedef std::unordered_multimap<int, int> Map;
    std::mt19937 random(1);
    Map map;
    for (int i = 0; i < 1000; ++i)
        map.insert(std::make_pair(int(random() % 300), i));
    for (int key = 0; key < 310; ++key) {
        Map::const_iterator oldItem, oldEnd, newItem, newEnd;
        Core::tie(oldItem, oldEnd) = map.equal_range(key);
        size_t n = 0;
        for (Stl::tie(newItem, newEnd) = map.equal_range(key); newItem != newEnd; ++newItem, ++oldItem, ++n)
            CHECK(newItem == oldItem);
        CHECK(newEnd == oldEnd);
        CHECK(n == map.count(key));
    }
}

// like the groups of SequenceModelEstimator: the order must stay the same, too
static void testConversion() {
    struct Node { double data[6]; };
    typedef const Node* History;
    typedef Core::conversion<History, size_t> OldHash;
    typedef Stl::conversion<History, size_t> NewHash;

    std::vector<Node> nodes(5000);
    std::unordered_map<History, int, OldHash> oldMap;
    std::unordered_map<History, int, NewHash> newMap;
    std::mt19937 random(2);
    CHECK(NewHash()(0) == 0);
    for (int i = 0; i < 10000; ++i) {
        History h = &nodes[random() % nodes.size()];
        CHECK(NewHash()(h) == OldHash()(h));
        ++oldMap[h];
        ++newMap[h];
    }
    CHECK(oldMap.size() == newMap.size());
    std::unordered_map<History, int, OldHash>::const_iterator o = oldMap.begin();
    std::unordered_map<History, int, NewHash>::const_iterator n = newMap.begin();
    for (; o != oldMap.end(); ++o, ++n)
        CHECK(*o == *n);
}

int main() {
    testInteger<u8>();
    testInteger<u16>();
    testInteger<u32>();
    testInteger<std::int8_t>();
    testInteger<std::int16_t>();
    testInteger<s32>();
    testFloatingPoint<float>();
    testFloatingPoint<double>();
    // Types.cc has no 64 bit integers by default
    CHECK(Stl::Type<std::int64_t>::min == std::numeric_limits<std::int64_t>::min());
    CHECK(Stl::Type<std::uint64_t>::max == std::numeric_limits<std::uint64_t>::max());
    testTie();
    testConversion();
    return 0;
}
