/*
 * Copyright (c) 2004-2005  RWTH Aachen University
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License Version 2 (June
 * 1991) as published by the Free Software Foundation.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, you will find it at
 * http://www.gnu.org/licenses/gpl.html, or write to the Free Software
 * Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110,
 * USA.
 *
 * Should a provision of no. 9 and 10 of the GNU General Public License
 * be invalid or become invalid, a valid provision is deemed to have been
 * agreed upon which comes closest to what the parties intended
 * commercially. In any case guarantee/warranty shall be limited to gross
 * negligent actions or intended actions or fraudulent concealment.
 */

#ifndef _STL_OBSTACK_HH
#define _STL_OBSTACK_HH

#include <algorithm> // some users of Core::Obstack rely on getting this from here
#include <cstddef>
#include <type_traits>
#include <vector>

#include "Assertions.hh"

namespace Stl {

/**
 * Stores many short sequences.  Each one is contiguous, and pointers to it
 * stay valid until clear() or destruction.
 */
template <class T>
class Obstack {
public:
    typedef T Item;
private:
    typedef std::vector<Item> Chunk;

    // A chunk never grows beyond its initial capacity, so its items never move,
    // not even when the vector of chunks does.
    std::vector<Chunk> chunks_;
    static_assert(std::is_nothrow_move_constructible<Chunk>::value, "chunks would be copied");

    /** @return a chunk with room for at least n more items */
    Chunk &provide(size_t n) {
        const size_t chunkCapacity = 4096;
        if (chunks_.empty() || chunks_.back().capacity() - chunks_.back().size() < n) {
            chunks_.emplace_back();
            chunks_.back().reserve(std::max(n, chunkCapacity));
        }
        return chunks_.back();
    }

public:
    Obstack() {}

    // The pointers to the sequences would not point into the copy.
    Obstack(const Obstack&) = delete;
    Obstack &operator=(const Obstack&) = delete;

    void clear() {
        chunks_.clear();
    }

    Item *add(const Item &i) {
        Chunk &chunk = provide(1);
        chunk.push_back(i);
        return &chunk.back();
    }

    /** Stores [begin, end) followed by a zero, i.e. Item().  The range may be part of this obstack. */
    Item *add0(const Item *begin, const Item *end) {
        require(begin <= end);
        Chunk &chunk = provide(end - begin + 1);
        const size_t start = chunk.size();
        // not insert(), which does not allow a range from the same vector
        for (; begin != end; ++begin) chunk.push_back(*begin);
        chunk.push_back(Item());
        return chunk.data() + start;
    }
};

} // namespace Stl

#endif // _STL_OBSTACK_HH
