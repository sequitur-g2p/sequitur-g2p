#include "StlUtility.hh"
#include "check.hh"

#include <algorithm>
#include <cfloat>
#include <cstdint>
#include <map>
#include <utility>

template <class T>
static void testLimits(T min, T max, T epsilon, T delta) {
    // std::min() and std::max() take references
    CHECK(std::max(Stl::Type<T>::max, T(0)) == max);
    CHECK(std::min(Stl::Type<T>::min, T(0)) == min);
    CHECK(std::max(Stl::Type<T>::epsilon, T(0)) == epsilon);
    CHECK(std::max(Stl::Type<T>::delta, T(0)) == delta);
}

static_assert(Stl::Type<u32>::max == 4294967295U, "must be a constant expression");
static_assert(Stl::Type<double>::min < 0, "must be a constant expression");

// like the search for multigrams in Translation.cc
static void testTie() {
    typedef std::multimap<int, int> Map;
    Map map;
    for (int i = 0; i < 30; ++i)
        map.insert(std::make_pair(i % 10, i));
    Map::const_iterator item, end;
    int n = 0;
    for (Stl::tie(item, end) = map.equal_range(7); item != end; ++item, ++n)
        CHECK(item->first == 7 && item->second == 7 + 10 * n);
    CHECK(n == 3);
    Stl::tie(item, end) = map.equal_range(10);
    CHECK(item == end);
}

// The hash must be the plain address, see StlUtility.hh.
static void testConversion() {
    const double data[3] = {};
    const Stl::conversion<const double*, size_t> hash = {};
    CHECK(hash(0) == 0);
    for (int i = 0; i < 3; ++i)
        CHECK(hash(data + i) == reinterpret_cast<size_t>(data + i));
}

int main() {
    testLimits<u8>(0, 255, 0, 1);
    testLimits<u16>(0, 65535, 0, 1);
    testLimits<u32>(0, 4294967295U, 0, 1);
    testLimits<std::int8_t>(-128, 127, 0, 1);
    testLimits<std::int16_t>(-32768, 32767, 0, 1);
    testLimits<s32>(INT32_MIN, 2147483647, 0, 1);
    testLimits<std::int64_t>(INT64_MIN, INT64_MAX, 0, 1);
    testLimits<std::uint64_t>(0, UINT64_MAX, 0, 1);
    testLimits<float>(-FLT_MAX, FLT_MAX, FLT_EPSILON, FLT_MIN);
    testLimits<double>(-DBL_MAX, DBL_MAX, DBL_EPSILON, DBL_MIN);
    testTie();
    testConversion();
    return 0;
}
