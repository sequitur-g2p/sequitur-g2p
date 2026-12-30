// Minimal support for the C++ tests, which are compiled and run by tests/test_cpp.py.
#ifndef _TESTS_CHECK_HH
#define _TESTS_CHECK_HH

#include <cstdlib>
#include <iostream>

// not assert(), which does nothing if NDEBUG is defined
#define CHECK(condition) \
    do { \
        if (!(condition)) { \
            std::cerr << __FILE__ << ":" << __LINE__ << ": failed: " << #condition << std::endl; \
            std::exit(1); \
        } \
    } while (0)

#endif // _TESTS_CHECK_HH
