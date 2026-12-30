// The contracts used by all other classes throw exceptions.
#include "Assertions.hh"
#include "check.hh"

#include <stdexcept>

static void half(int i) {
    require(i % 2 == 0);
}

int main() {
    half(2);
    bool isThrown = false;
    try {
        half(1);
    } catch (const std::logic_error&) {
        isThrown = true;
    }
    CHECK(isThrown);
    return 0;
}
